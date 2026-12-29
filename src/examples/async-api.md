# Асинхронное API для кинотеатра

Задача каталога фильмов совпадает с задачей электронного журнала эксперимента, портала выдачи данных или системы управления установкой: по идентификатору получить запись, обратившись сначала к кешу, а затем к хранилищу, и отдать её по HTTP, не заставляя при этом ждать остальных клиентов. При замене существительных, когда вместо фильма подставляется выстрел, а вместо жанра тип детектора, получается сервис, отдающий данные, снятые в эксперименте.

Предметная область, посторонняя физике, выбрана намеренно: когда в примере присутствует пучок, внимание сосредотачивается на пучке, а устройство программы остаётся незамеченным. Здесь же рассматривается именно архитектура: слои, асинхронный ввод-вывод, кеш и работа с подключёнными хранилищами. Та же архитектура лежит в основе главы про [цифрового двойника](./accumulator.md), где наружу выставляются каналы EPICS, и главы про [помощника оператора](./sava.md), где сервисы взаимодействуют через очереди.

Данные хранятся в полнотекстовом поисковом движке Elasticsearch, а часто запрашиваемые ответы кешируются в Redis, чтобы не обращаться к поиску повторно. Всё взаимодействие с внешними хранилищами асинхронное, и пока один запрос ожидает ответа от базы, сервис обслуживает десятки других, поступивших в ту же секунду. Механика `async`/`await` была разобрана в главе про [асинхронность](../perf/async.md).

## Структура проекта

Проект разделён на слои. Каждый каталог, названный по отведённой ему роли, отвечает за одну задачу.

```
project/
├── Dockerfile
├── requirements.txt
├── src/
│   ├── main.py
│   ├── api/
│   │   └── v1/
│   │       └── film.py
│   ├── core/
│   │   ├── config.py
│   │   └── logger.py
│   ├── db/
│   │   ├── elastic.py
│   │   └── redis.py
│   ├── models/
│   │   └── film.py
│   └── services/
│       └── film.py
```

Такое разделение называется слоистой архитектурой: `api` знает про `services`, `services` — про `db` и `models`, но не наоборот. Благодаря этому источник данных заменяется без изменения ни одного обработчика HTTP-запросов: при переходе с Elasticsearch на PostgreSQL правятся слой `db` и один метод сервиса, `_get_film_from_elastic`, а `api` и `models` остаются прежними. Чтобы изменения затрагивали только `db`, хранилище скрывается за интерфейсом-репозиторием с методом `get_by_id`, который сервис получает через `Depends`. Тогда сервис зависит уже не от хранилища, а от интерфейса, реализация которого из `db` подставляется извне: зависимости направлены к предметной области, и так устроены луковичная и чистая архитектура [13].

## Основные зависимости

Здесь разбирается учебный проект осени 2020 года. Версии ниже объясняют синтаксис листингов. Для нового сервиса сначала выберите поддерживаемые версии библиотек. В примере оставлен старый интерфейс клиентов, а проверки запуска, чтение идентификатора и обращение к кешу показаны с поправками.

```txt
aioredis==1.3.1
elasticsearch[async]==7.9.1
fastapi==0.61.1
orjson==3.4.1
uvicorn==0.12.2
uvloop==0.14.0
```

**FastAPI** строит описание API по аннотациям типов. Приложение запускает сервер `uvicorn`. В качестве цикла событий можно использовать `uvloop`, а для сериализации JSON в проекте выбран `orjson`. При работе с Redis и Elasticsearch важны асинхронные клиенты. Обычный блокирующий вызов внутри `async def` остановил бы на время запроса и другие корутины того же цикла событий.

Что изменилось в интерфейсах библиотек с тех пор?

* Клиент Redis теперь можно импортировать из [`redis.asyncio`](https://redis.readthedocs.io/en/stable/examples/asyncio_examples.html). Вместо `create_redis_pool` создают клиент через `Redis.from_url`, срок жизни в секундах передают как `ex=300`, а для освобождения ресурсов вызывают `await client.aclose()`.
* В современном [клиенте Elasticsearch](https://www.elastic.co/docs/reference/elasticsearch/clients/python/async) указывайте схему в адресе узла и имена аргументов при вызове `await es.get(index="movies", id=film_id)`.
* Для запуска и остановки FastAPI вместо пары событий `startup` и `shutdown` можно использовать [менеджер контекста `lifespan`](https://fastapi.tiangolo.com/advanced/lifespan/). Соединения открывают до `yield` и закрывают в `finally`.
* В [Pydantic 2](https://docs.pydantic.dev/latest/migration/) убраны настройки `json_loads` и `json_dumps`. Методы `parse_raw` и `json` оставлены для совместимости и помечены устаревшими. Для JSON применяют `model_validate_json` и `model_dump_json`. В новых версиях FastAPI для обычного ответа достаточно [указать модель](https://fastapi.tiangolo.com/tutorial/response-model/).

## Конфигурация

В `core/logger.py` находится словарь настроек журнала. Для запуска примера достаточно строки `LOGGING = {"version": 1, "disable_existing_loggers": False}`.

**core/config.py:**

```python
import os
from logging import config as logging_config
from core.logger import LOGGING

logging_config.dictConfig(LOGGING)

PROJECT_NAME = os.getenv('PROJECT_NAME', 'movies')
REDIS_HOST = os.getenv('REDIS_HOST', '127.0.0.1')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
ELASTIC_HOST = os.getenv('ELASTIC_HOST', '127.0.0.1')
ELASTIC_PORT = int(os.getenv('ELASTIC_PORT', 9200))
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
```

Все настройки читаются из переменных окружения со значениями по умолчанию, подобранными для локальной разработки. Это [12-факторный подход](https://12factor.net/config), при котором один и тот же собранный образ приложения работает и на ноутбуке, и в продакшене, а меняются только переменные окружения.

## База данных

**db/elastic.py:**

```python
from typing import Optional
from elasticsearch import AsyncElasticsearch

es: Optional[AsyncElasticsearch] = None

async def get_elastic() -> AsyncElasticsearch:
    if es is None:
        raise RuntimeError("Клиент Elasticsearch не запущен")
    return es
```

**db/redis.py:**

```python
from typing import Optional
from aioredis import Redis

redis: Optional[Redis] = None

async def get_redis() -> Redis:
    if redis is None:
        raise RuntimeError("Клиент Redis не запущен")
    return redis
```

Здесь объявлены переменные для клиентов. Пока приложение не запущено, обе равны `None`. Клиентов создаёт обработчик запуска из следующего листинга. FastAPI получает уже готовые объекты через `get_elastic()` и `get_redis()`.

## Основное приложение

**main.py:**

```python
import aioredis
import uvicorn
from elasticsearch import AsyncElasticsearch
from fastapi import FastAPI
from fastapi.responses import ORJSONResponse

from api.v1 import film
from core import config
from db import elastic, redis

app = FastAPI(
    title=config.PROJECT_NAME,
    docs_url='/api/openapi',
    openapi_url='/api/openapi.json',
    default_response_class=ORJSONResponse,
)

@app.on_event('startup')
async def startup():
    es = AsyncElasticsearch(
        hosts=[f'http://{config.ELASTIC_HOST}:{config.ELASTIC_PORT}']
    )
    try:
        pool = await aioredis.create_redis_pool(
            (config.REDIS_HOST, config.REDIS_PORT), minsize=10, maxsize=20
        )
    except BaseException:
        await es.close()
        raise
    elastic.es, redis.redis = es, pool

@app.on_event('shutdown')
async def shutdown():
    pool, es = redis.redis, elastic.es
    redis.redis = elastic.es = None
    try:
        if pool is not None:
            pool.close()
            await pool.wait_closed()
    finally:
        if es is not None:
            await es.close()

app.include_router(film.router, prefix='/api/v1/film', tags=['film'])

if __name__ == '__main__':
    uvicorn.run(app, host='127.0.0.1', port=8000)
```

Это точка входа. Соединения с базами, созданные в обработчике события `startup`, закрываются в парном обработчике `shutdown`: открывать их на каждый запрос было бы расточительно, поэтому используется пул соединений (`minsize=10, maxsize=20`). Обработчики запросов подключаются роутером с префиксом `/api/v1/`, а версия, включённая в URL, позволит впоследствии выпустить `v2`, не нарушая работу уже написанных клиентов.

Для локальной проверки из каталога `src` выполните `python main.py`. Документация откроется по адресу `http://127.0.0.1:8000/api/openapi`. Для запроса фильма нужны Redis и индекс `movies` в Elasticsearch. В контейнере, доступном через опубликованный порт, сервер внутри контейнера должен слушать на `0.0.0.0`, а ограничение доступа снаружи задают на стороне Docker.

## API слой

**api/v1/film.py:**

```python
from http import HTTPStatus
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from services.film import FilmService, get_film_service

router = APIRouter()

class Film(BaseModel):
    id: str
    title: str

@router.get('/{film_id}', response_model=Film)
async def film_details(
    film_id: str, 
    film_service: FilmService = Depends(get_film_service)
) -> Film:
    film = await film_service.get_by_id(film_id)
    if not film:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, 
            detail='film not found'
        )
    return Film(id=film.id, title=film.title)
```

Слой HTTP является тонким: он принимает запрос, вызывает сервис и возвращает ответ или ошибку 404. Бизнес-логика в нём отсутствует.

Строка `Depends(get_film_service)` осуществляет **внедрение зависимостей**. FastAPI самостоятельно вызывает `get_film_service`, а тот получает клиентов Redis и Elasticsearch, созданных при старте. Обработчику не требуется знать, откуда берутся соединения, а в тестах их легко подменить заглушками. Класс `Film(BaseModel)` описывает формат ответа, а pydantic проверяет типы и добавляет схему в автодокументацию, опубликованную по адресу `/api/openapi`.

## Сервисный слой

**services/film.py:**

```python
from typing import Optional
from aioredis import Redis
from elasticsearch import AsyncElasticsearch, NotFoundError
from fastapi import Depends

from db.elastic import get_elastic
from db.redis import get_redis
from models.film import Film

class FilmService:
    def __init__(self, redis: Redis, elastic: AsyncElasticsearch):
        self.redis = redis
        self.elastic = elastic
    
    async def get_by_id(self, film_id: str) -> Optional[Film]:
        film = await self._film_from_cache(film_id)
        if not film:
            film = await self._get_film_from_elastic(film_id)
            if not film:
                return None
            await self._put_film_to_cache(film)
        return film
    
    async def _get_film_from_elastic(self, film_id: str) -> Optional[Film]:
        try:
            doc = await self.elastic.get(index='movies', id=film_id)
        except NotFoundError as exc:
            if isinstance(exc.info, dict) and exc.info.get('found') is False:
                return None
            raise  # например, не создан сам индекс
        return Film(**{**doc['_source'], 'id': doc['_id']})

    async def _film_from_cache(self, film_id: str) -> Optional[Film]:
        data = await self.redis.get(f'film:{film_id}')
        return Film.parse_raw(data) if data is not None else None

    async def _put_film_to_cache(self, film: Film):
        await self.redis.set(f'film:{film.id}', film.json(), expire=60 * 5)


def get_film_service(
    redis: Redis = Depends(get_redis),
    elastic: AsyncElasticsearch = Depends(get_elastic),
) -> FilmService:
    return FilmService(redis, elastic)
```

В этом слое сосредоточена вся логика. Метод `get_by_id` реализует шаблон **cache-aside**: сначала выполняется обращение к кешу, при промахе — к основному хранилищу, после чего найденный результат помещается в кеш на будущее (здесь на 5 минут, `expire=60 * 5`). Приватные методы с подчёркиванием разделяют три операции: получение из Elasticsearch, получение из кеша и запись в кеш.

Идентификатор документа Elasticsearch хранится в `_id`. Поле `id` внутри `_source` может отсутствовать. При чтении и записи в Redis используем один формат ключа, например `film:42`. Если в ответе Elasticsearch есть `found: false`, отсутствует сам фильм. Ошибку отсутствующего индекса нельзя выдавать за отсутствие фильма.

Дороги соединения, а объект `FilmService` лишь хранит две ссылки на готовых клиентов. Его можно создавать на запрос. В исходном проекте у фабрики стоял декоратор `@lru_cache()`. Он кеширует результат для конкретных аргументов в пределах процесса. При одновременных первых вызовах [вычисление может повториться](https://docs.python.org/3/library/functools.html#functools.lru_cache). Кроме того, в кеше задержатся и сами клиенты после остановки приложения.

## Модели

**models/film.py:**

```python
import orjson
from pydantic import BaseModel

def orjson_dumps(v, *, default):
    return orjson.dumps(v, default=default).decode()

class Film(BaseModel):
    id: str
    title: str
    description: str
    
    class Config:
        json_loads = orjson.loads
        json_dumps = orjson_dumps
```

Модель из `models/film.py` описывает содержимое записи в кеше. Pydantic проверяет поля, собранные из ответа Elasticsearch, и восстанавливает объект из JSON при чтении из Redis. В этой версии Pydantic класс `Config` задаёт функции для работы с JSON. Вспомогательная функция декодирует байты, поскольку метод `json()` должен вернуть строку.

Моделей здесь две: `models.film.Film` с полным набором полей и `Film` из слоя API всего с двумя. Это не дублирование: первая описывает содержимое хранилища, вторая — контракт, обещанный наружу. Добавление поля в хранилище не нарушает контракт, обещанный клиентам.

## Приёмы, заслуживающие заимствования

При проектировании сервиса для своей установки стоит рассмотреть следующие приёмы.

* **разделение на слои**, при котором API, логика и доступ к данным существуют отдельно и заменяются независимо;
* **внедрение зависимостей**, когда код не создаёт необходимые соединения сам, а получает их извне, что одновременно делает его тестируемым;
* **настройки через переменные окружения**, позволяющие передать адреса рабочих серверов при запуске. В коде оставлены локальные значения по умолчанию.
* **кеширование** часто запрашиваемых данных, если допустима задержка их обновления;
* **версионирование API**, при котором `/api/v1/` появляется с первого дня, чтобы впоследствии не нарушать работу существующих клиентов;
* **асинхронный ввод-вывод**, позволяющий обслуживать другие запросы в ожидании ответа хранилища. При этом по-прежнему нужно ограничивать время ожидания и число соединений.

Запуск осуществляется в контейнерах, где Dockerfile для приложения соседствует с образами Redis и Elasticsearch, связанными через Docker Compose. Устройство такой сборки было разобрано в главе про [Docker](../dev/docker.md).
