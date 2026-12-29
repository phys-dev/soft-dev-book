# Асинхронность

Сколько бы потоков ни было запущено, в обычной сборке CPython GIL пропускает через интерпретатор только один из них (о сборке без GIL — в главе [«Многопоточность и GIL»](./gil.md)), а запускать больше одновременно вычисляющих процессов, чем ядер, не имеет смысла.

Существует класс задач, в которых процессор не является узким местом. Программа, скачивающая тысячу файлов или опрашивающая сотню приборов по сети, почти всё время **ожидает**. Запрос, отправленный по сети, ушёл, ответ не пришёл, работы нет. Выделять под каждое такое ожидание отдельный поток расточительно, поскольку поток, отданный под простой, требует памяти и переключений контекста, а полезной работы не выполняет.

Асинхронность поручает одному потоку тысячу ожиданий сразу: пока один запрос ожидает ответа, выполняется другой. Механику обеспечивают генераторы и корутины, разобранные в главе [«Итераторы, генераторы и корутины»](../dev/python/async.md): планировщику необходима функция, способная приостановиться и продолжить с того же места.

> **Слайды к главе.** Основы асинхронности изложены также в пятой части лекции «Итераторы, генераторы и корутины» (цикл событий на генераторах, async и await, задачи и тайм-ауты, асинхронная итерация) с демонстрациями в интерактивной оболочке; слайды лекции доступны [на сайте книги](https://phys-dev.github.io/soft-dev-book/slides/lecture-07.html#/sec-aio) и [в PDF](https://github.com/phys-dev/soft-dev-book/releases/latest/download/soft-dev-book-lecture-07.pdf).

<iframe src="../slides/lecture-07.html#/sec-aio" title="Слайды лекции «Итераторы, генераторы и корутины»: async и await" loading="lazy" allowfullscreen style="width:100%; aspect-ratio:16/10; border:0; border-radius:6px"></iframe>

## Работа с разными типами задач

Долгое время природу нагрузки внутри программы можно было не учитывать, поскольку приложения писались большими и монолитными, а проблемы с производительностью решались грубой силой: добавленными потоками, дополнительными процессами или ещё одной машиной, установленной в стойку.

Сегодня одних процессов и потоков недостаточно, и выбор инструмента начинается с вопроса, чем занята программа. Задачи разделяют на три типа:

- **CPU bound-задачи.** Задачи, требующие интенсивного использования процессора, среди которых сложные математические модели, обучение нейронных сетей, рендеринг графики и вычисление хешей.

- **I/O bound-задачи (non-RAM I/O bound).** Задачи, в которых основная часть работы приходится на ввод/вывод информации *I/O* или *input/output*, относящиеся в основном к работе с файловой системой и с сетью. 

- **Memory bound-задачи (RAM I/O bound).** Задачи с интенсивной работой с оперативной памятью, возникающие, как правило, в сложных математических моделях. Из-за медленной работы с оперативной памятью всё больше моделей обрабатывается на видеокартах, устроенных иначе. Другим примером служит обработка огромного объёма данных в *Map-Reduce*-системах, например таких как *Spark*, выполняющаяся тем быстрее, чем больше оперативной памяти.

Подробнее об этом рассказано в англоязычных статьях [о значении терминов CPU bound и I/O bound](https://stackoverflow.com/questions/868568/what-do-the-terms-cpu-bound-and-i-o-bound-mean) и [о производительности](https://link.springer.com/chapter/10.1007/978-1-4842-4932-1_15).

Из-за массового перехода на микросервисы количество сетевого взаимодействия между системами многократно возросло, а вместе с ним и нагрузка, приходящаяся на базы данных. Проблемы работы с сетью или с доступом к БД относятся к I/O bound-задачам, сводящимся к ожиданию ответа на запрос, отправленный во внешнюю систему. Такой класс задач в монолитных системах решался пулом потоков, [thread pool](https://en.wikipedia.org/wiki/Thread_pool), которого с ростом сетевой нагрузки между множеством сервисов стало недостаточно.

Классическим ответом на I/O bound-нагрузку является добавление ресурсов, однако приобретать серверы вместо того, чтобы разбираться с кодом, способны лишь компании с большими бюджетами. В лаборатории этот путь закрыт, и остаётся писать код, рассчитанный на такую нагрузку.

Рассмотрим приложение, обращающееся к некоторому сайту-агрегатору за данными по фильмам и сохраняющее полученное в БД (ссылка на сайт вымышленная):


```python
import requests

def do_some_logic(data):
    pass
  
def save_to_database(data):
    pass

data = requests.get('https://data.aggregator.com/films')
processed_data = do_some_logic(data)
save_to_database(processed_data)
```

Код линейный, и пока запрос один, проблем нет, однако как только приложению приходится обслуживать многих клиентов одновременно, время ответа возрастает. Бо́льшую часть времени интерпретатор не выполняет ничего полезного, а ожидает запроса от клиента, ожидает ответа от внешнего сайта, ожидает записи, подтверждённой базой. А клиенты в это время ожидают его.

Схема выполнения программы:

![1_1_AsyncAPI_1_1629286149.png](1_1_AsyncAPI_1_1629286149.png)

Тип задачи в каждой ячейке:

![1.1_3_AsyncAPI_1_1629286157.png](1.1_3_AsyncAPI_1_1629286157.png)

Интуитивно представляется, что время распределено между ячейками примерно поровну, однако в действительности картина иная:

![1_2_AsyncAPI_2_1629286153.png](1_2_AsyncAPI_2_1629286153.png)

Бо́льшую часть времени программа ожидает ввода/вывода, а полезная работа теряется на этом фоне.
Если операции независимы, их можно выполнять в нескольких потоках. Когда поток ожидает данные от сокета, стандартная библиотека CPython освобождает GIL. В это время другой поток может обрабатывать уже полученные данные.

Выполнение программы с потоками:

![S1.1_4_AsyncAPI_1_1629286161.png](S1.1_4_AsyncAPI_1_1629286161.png)

Пусть каждый из двух запросов занимает секунду, почти целиком уходящую на ожидание ответа. Если сервер обслуживает их одновременно, оба ответа можно получить примерно за секунду. При последовательной обработке запросов сервером такого выигрыша не будет.

За каждый поток приходится платить памятью под стек и временем на переключение контекста. Если потоки обращаются к общим данным и хотя бы один изменяет их, результат может зависеть от порядка выполнения операций. Пример такой гонки разобран в главе о [потоках и процессах](./gil.md).

Рассмотрим, как организовать ожидание данных от многих сокетов в одном потоке.

## Event-loop

Цикл событий является ядром асинхронных программ в Python. Разберём простую реализацию, предложенную Дэвидом Бизли (David Beazley) [в 2009 году](https://web.archive.org/web/20250108084634/http://www.dabeaz.com/coroutines/Coroutines.pdf): в ней отсутствуют конструкции, которыми с тех пор дополнились промышленные реализации, и устройство просматривается полностью. [Код Бизли](https://web.archive.org/web/20240119054015/http://www.dabeaz.com/coroutines/pyos8.py) приведён к современной версии Python.

Архитектура цикла событий:

![1_Event_Loop_1629282397.png](1_Event_Loop_1629282397.png)

Рассмотрим блоки:

- **Планировщик (Scheduler)**. Корень всей программы. Обрабатывает задачи, собранные в очереди, и следит за их правильным переключением между собой.
- **Очередь задач (Task queue)**. Здесь накапливаются новые задачи, поставленные на исполнение.
- **Задача (Task)**. Основной блок работы цикла событий. В задачах хранится информация о выполняемой корутине. Способна обрабатывать цепочку вложенных корутин.
- **Корутина (Coroutine)**. Исполняемый код, которым оперирует планировщик задач.
- **Системный вызов (SystemCall)**. Блоки кода, расширяющие функциональность планировщика.
- **Корутина для выполнения работы с I/O (I/O-tasks)**. В планировщик добавляется специальная задача (Task), предназначенная для обработки I/O-событий от ОС.
- **Селектор (Selector)**. Он принимает события от ОС и передаёт работу корутинам, ожидающим обработки I/O-сообщений.

Планировщик по очереди передаёт управление готовым задачам. Если одна из них не вернёт управление, следующая не начнёт работу.


```python
from __future__ import annotations

from collections import deque
from collections.abc import Generator


class Scheduler:
    def __init__(self):
        self.ready = deque()
        self.task_map = {}

    def add_task(self, coroutine: Generator) -> int:
        new_task = Task(coroutine)
        self.task_map[new_task.tid] = new_task
        self.schedule(new_task)
        return new_task.tid

    def exit(self, task: Task):
        del self.task_map[task.tid]

    def schedule(self, task: Task):
        self.ready.append(task)

    def _run_once(self):
        task = self.ready.popleft()
        try:
            result = task.run()
        except StopIteration:
            self.exit(task)
            return
        self.schedule(task)

    def event_loop(self):
        while self.task_map:
            self._run_once()
```


Вся работа происходит в функции `event_loop()`, извлекающей задачи одну за другой. В функции `_run_once()` осуществляется обработка одной итерации цикла событий, где поочерёдно извлекаются и запускаются задачи, поставленные в очередь. Если задача не завершилась, то она возвращается в очередь `self.ready`. Очередь — `collections.deque`: планировщик работает в одном потоке, и синхронизированная `queue.Queue` с блокирующим `get` здесь не нужна. Выполненные задачи удаляет из планировщика функция `exit()`.

Задачу добавляет функция `add_task()`: она принимает корутину и создаёт с ней задачу в планировщике. Уже созданную задачу ставит в планировщик функция `schedule()`.

Задачу опишем классом `Task`. Для запросов к планировщику введём базовый класс `SystemCall`. Пример такого запроса появится ниже.


```python
import types
from collections.abc import Generator

class SystemCall:
    def handle(self, sched, task):
        raise NotImplementedError


class Task:
    task_id = 0

    def __init__(self, target: Generator):
        Task.task_id += 1
        self.tid = Task.task_id  # Task ID
        self.target = target  # Target coroutine
        self.sendval = None  # Value to send
        self.stack = []  # Call stack

    def run(self):
        while True:
            try:
                result = self.target.send(self.sendval)
            except StopIteration as stop:
                if not self.stack:
                    raise
                self.target = self.stack.pop()
                self.sendval = stop.value
                continue

            self.sendval = None
            if isinstance(result, SystemCall):
                return result
            if isinstance(result, types.GeneratorType):
                self.stack.append(self.target)
                self.target = result
            elif self.stack:
                self.sendval = result
                self.target = self.stack.pop()
            else:
                return
```

Задача представляет собой обёртку вокруг генератора. У каждой задачи есть свой `tid`, по которому планировщик находит её в словаре `task_map`. Когда вложенный генератор завершается через `return x`, значение `x` доступно в `StopIteration.value`. В учебной реализации первое обычное значение, переданное вложенным генератором через `yield`, также считается результатом вызова. Это соглашение нашего планировщика.

Задача выполняет корутины методом `run()`. Пусть имеется корутина, вызывающая другую корутину, а та вызывает третью:


```python
def square(x):
    yield x * x

def add(x, y):
    yield from square(x + y)

def main():
    result = yield add(1, 2)
    print(result)
    yield
```

Это несколько изменённый [код Бизли](https://web.archive.org/web/20240119054021/http://www.dabeaz.com/coroutines/trampoline.py) из его выступления. Выполним эту цепочку корутин внутри `Task`.


```python
task = Task(main())
task.run()
```

    9


Аналогично выполняются и остальные корутины, вложенные в цепочку. Остаётся научить планировщик работать с вводом-выводом.

Для этого ему потребуется селектор, обёртка над механизмом операционной системы, способным ожидать событий одновременно на многих файловых дескрипторах, зарегистрированных программой.


```python
import logging
from collections import deque
from collections.abc import Generator
from selectors import DefaultSelector, EVENT_READ, EVENT_WRITE


logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self):
        self.ready = deque()
        self.selector = DefaultSelector()
        self.task_map = {}
        self.add_task(self.io_task())

    def add_task(self, coroutine: Generator) -> int:
        new_task = Task(coroutine)
        self.task_map[new_task.tid] = new_task
        self.schedule(new_task)
        return new_task.tid

    def exit(self, task: Task):
        logger.info('Task %d terminated', task.tid)
        del self.task_map[task.tid]

    # I/O waiting
    def wait_for_read(self, task: Task, fd: int):
        try:
            key = self.selector.get_key(fd)
        except KeyError:
            self.selector.register(fd, EVENT_READ, (task, None))

        else:
            mask, (reader, writer) = key.events, key.data
            self.selector.modify(fd, mask | EVENT_READ, (task, writer))

    def wait_for_write(self, task: Task, fd: int):
        try:
            key = self.selector.get_key(fd)
        except KeyError:
            self.selector.register(fd, EVENT_WRITE, (None, task))

        else:
            mask, (reader, writer) = key.events, key.data
            self.selector.modify(fd, mask | EVENT_WRITE, (reader, task))

    def _remove_reader(self, fd: int):
        try:
            key = self.selector.get_key(fd)
        except KeyError:
            pass
        else:
            mask, (reader, writer) = key.events, key.data
            mask &= ~EVENT_READ
            if not mask:
                self.selector.unregister(fd)
            else:
                self.selector.modify(fd, mask, (None, writer))

    def _remove_writer(self, fd: int):
        try:
            key = self.selector.get_key(fd)
        except KeyError:
            pass
        else:
            mask, (reader, writer) = key.events, key.data
            mask &= ~EVENT_WRITE
            if not mask:
                self.selector.unregister(fd)
            else:
                self.selector.modify(fd, mask, (reader, None))

    def io_poll(self, timeout: float | None):
        if not self.selector.get_map():
            return              # ожидающих ввода-вывода нет: блокироваться не на чем
        events = self.selector.select(timeout)
        for key, mask in events:
            fileobj, (reader, writer) = key.fileobj, key.data
            if mask & EVENT_READ and reader is not None:
                self.schedule(reader)
                self._remove_reader(fileobj)
            if mask & EVENT_WRITE and writer is not None:
                self.schedule(writer)
                self._remove_writer(fileobj)

    def io_task(self) -> Generator:
        while True:
            if not self.ready:
                self.io_poll(None)
            else:
                self.io_poll(0)
            yield

    def schedule(self, task: Task):
        self.ready.append(task)

    def _run_once(self):
        task = self.ready.popleft()
        try:
            result = task.run()
        except StopIteration:
            self.exit(task)
            return
        if isinstance(result, SystemCall):
            result.handle(self, task)
        else:
            self.schedule(task)

    def event_loop(self):
        while len(self.task_map) > 1:   # кроме самой io_task
            self._run_once()
```

При создании планировщика в очередь ставится служебная задача `io_task`. Она получает от селектора накопившиеся события и возвращает управление планировщику. Цикл работает, пока в `task_map` есть хотя бы одна задача помимо `io_task`. После её завершения в тот же планировщик можно добавить новые задачи и снова вызвать `event_loop()`.

Если очередь задач пуста, селектор ожидает событий без тайм-аута, до появления новых. В противном случае тайм-аут равен 0, чтобы сразу забрать все события, накопленные операционной системой. Когда ни один дескриптор не зарегистрирован, `io_poll` сразу возвращается: ожидание без тайм-аута на пустом селекторе заблокировало бы программу навсегда.

Для одного дескриптора могут ожидаться два разных события. В `key.data` хранится пара `(reader, writer)`. В этой реализации на каждое направление приходится не более одной ожидающей задачи. После готовности к чтению убирается только соответствующая подписка. Сам сокет при этом остаётся открытым.

Для работы с сокетами в классе `Scheduler` определены четыре метода:
- `wait_for_read`,
- `wait_for_write`,
- `_remove_reader`,
- `_remove_writer`.

Два первых метода регистрируют интерес к чтению и записи, два последних снимают соответствующую подписку. Ожиданием занимается операционная система. Решение о том, какую корутину продолжить, принимает планировщик.

До сих пор задача могла только уступить управление или завершить работу. Как ей запустить ещё одну задачу и получить её номер? Для этого передадим через `yield` объект класса `NewTask`.

```python
class NewTask(SystemCall):
    def __init__(self, target: Generator):
        self.target = target

    def handle(self, sched: Scheduler, task: Task):
        task.sendval = sched.add_task(self.target)
        sched.schedule(task)
```

Метод `Task.run` вернёт этот объект методу `Scheduler._run_once`. Обработчик добавит дочернюю задачу, запишет её номер в `sendval` и вернёт родительскую задачу в очередь готовых. При возобновлении родитель получит номер как результат выражения `yield`.

```python
def child():
    print("Дочерняя задача")
    yield

def parent():
    tid = yield NewTask(child())
    print("Номер дочерней задачи", tid)

sched = Scheduler()
try:
    sched.add_task(parent())
    sched.event_loop()
    assert len(sched.task_map) == 1
finally:
    sched.selector.close()
```

Сначала появится сообщение дочерней задачи. Она попала в очередь раньше, чем обработчик вернул в неё родителя. Сам номер зависит от того, сколько объектов `Task` уже создано.

Последней проблемой являются блокирующие операции. Пока запущенная операция не завершится, цикл событий останавливается вместе с ней. Решается это на уровне сокетов: вызов `socket.setblocking(False)` переводит сокет в неблокирующий режим, и вместо ожидания он немедленно сообщает, что данных пока нет. Ожидать их будет селектор, сразу за всех.

## Asyncio

`asyncio` является основной встроенной библиотекой для асинхронного программирования.

С версии Python 3.5 в языке есть синтаксис `async` и `await` (PEP 492). Вызов функции `async def` без `yield` возвращает объект корутины. Выражение `await` приостанавливает её до получения результата и при необходимости передаёт управление циклу событий. Если в теле `async def` есть `yield`, при вызове создаётся асинхронный генератор. Эта возможность появилась в Python 3.6 (PEP 525). В обычном файле программы `await` допустим внутри `async def`. В IPython его можно использовать и на верхнем уровне.


Простая программа с async/await:


```python
import random
import asyncio


async def func():
    r = random.random()
    await asyncio.sleep(r)
    return r


async def value():
    result = await func()
    print(result)


if __name__ == '__main__':
    asyncio.run(value())
```

Функция `asyncio.run` создаёт планировщик задач, устроенный по разобранным выше принципам, и закрывает его по завершении. Переключением между корутинами управляет `await`.

Основные функции `asyncio`:

- `gather(*aws)` запускает переданные корутины как задачи и ожидает все, возвращая результаты в порядке аргументов; корутины передаются отдельными аргументами, список — через распаковку `gather(*coros)`, иначе возникает `TypeError`. Выполнение конкурентное: ожидания перекрываются в одном потоке.
- `sleep` приостанавливает корутину на определённое количество секунд, отдавая управление циклу событий.
- `wait_for(aw, timeout)` ограничивает время ожидания одного объекта и отменяет его по истечении (с Python 3.11 для этого служит `asyncio.timeout`); `wait` ожидает набор задач по условию `return_when` и с Python 3.11 принимает только задачи и `Future`, но не корутины.

Основные функции `event_loop`:

- `get_event_loop` возвращает цикл событий текущего потока; с Python 3.12 вызов без текущего цикла выдаёт `DeprecationWarning` и создаёт цикл, а если цикл уже снят, например после `asyncio.run`, возбуждает `RuntimeError`; в 3.14 неявное создание цикла убрано. Внутри корутины цикл получают функцией `get_running_loop`, а в новом коде вместо связки `get_event_loop` и `run_until_complete` используется одна строка `asyncio.run(...)`.
- `run_until_complete` выполняет цикл до завершения переданной корутины или `Future`; `asyncio.run` (Python 3.7) — точка входа программы: создаёт цикл, выполняет корутину и закрывает цикл.
- `shutdown_asyncgens` закрывает незавершённые асинхронные генераторы вызовом `aclose`; `asyncio.run` вызывает его сам, а при ручном управлении циклом о нём часто забывают.
- `call_soon` ставит обычную функцию (не корутину) в очередь на ближайшую итерацию цикла и не ожидает её выполнения. Поставленная таким образом функция может бесконечно переставлять саму себя.

Ключевым отличием asyncio от предложенной реализации является то, что asyncio работает на функциях обратного вызова, колбэках (callback). Этот механизм распределяет время между задачами справедливее. Каждая корутина встаёт в очередь и дожидается исполнения, тогда как в простом планировщике переключения не произойдёт, пока вся цепочка корутин не выполнится, а остальные задачи, поставленные в очередь, всё это время простаивают. Недостатком колбэков является callback hell, когда после вызова каждой функции необходимо вызвать ещё одну функцию и ещё одну:


```python
func1.add_callback(
    func2.add_callback(
                func3.add_callback(func4)
        )
) 
```


Синтаксис async/await позволяет этого избежать.


```python
await func4()
await func3()
await func2()
await func1() 
```


Это возможно благодаря классу `Future`, скрывающему колбэки и делающему код линейным. Создавать `Future` вручную в современном коде почти не приходится: это выполняют `create_task` и `gather`.

### Задачи, тайм-ауты и группы задач

Корутины выполняются одновременно, только если каждая обёрнута в задачу (`Task`): последовательные `await a()` и `await b()` выполняют их по очереди. Задачи создают `gather`, `create_task` и группы задач.

| Средство `asyncio` | Назначение |
|---|---|
| `run(main())` | цикл событий для программы |
| `await gather(a, b, c)` | одновременное ожидание; результаты в порядке аргументов |
| `create_task(c)` | запуск корутины в фоне; ссылку на задачу сохраняют |
| `TaskGroup()` (Python 3.11) | Если задача завершается исключением, отличным от `CancelledError`, группа отменяет остальные задачи и дожидается их завершения. |
| `timeout(s)` (Python 3.11) | ограничение времени блока: `TimeoutError` |
| `to_thread(f, ...)` (Python 3.9) | блокирующая функция в отдельном потоке |

`create_task` ставит корутину в цикл событий и возвращает объект `Task`, который можно ожидать позже; ссылку на задачу сохраняют, иначе её может уничтожить сборщик мусора. С Python 3.11 предпочтительна группа задач `TaskGroup`: задачи, созданные в блоке `async with`, ожидаются при выходе из блока, а ошибка одной из них отменяет остальные и выходит наружу как `ExceptionGroup`, которую разбирает конструкция `except*`. После выхода из блока незавершённых задач не остаётся. Опрос нескольких приборов с отказом одного:

```python
import asyncio

async def poll(name, delay):
    await asyncio.sleep(delay)
    return name, delay

async def broken(name, delay):
    await asyncio.sleep(delay)
    raise ConnectionError(f'{name}: нет ответа')

async def survey():
    try:
        async with asyncio.TaskGroup() as tg:
            a = tg.create_task(poll('A', 0.3))
            tg.create_task(broken('B', 0.1))
    except* ConnectionError as eg:
        print('ошибки:', [str(e) for e in eg.exceptions])
    print('A отменена:', a.cancelled())

asyncio.run(survey())
```

```text
ошибки: ['B: нет ответа']
A отменена: True
```

`asyncio.timeout` ограничивает время блока: при превышении отменяется текущая задача, а вместе с ней — задачи, которые она ожидает через `gather` или `TaskGroup`, и блок завершается `TimeoutError`.

```python
async def limited():
    try:
        async with asyncio.timeout(0.6):
            return await asyncio.gather(poll('A', 0.3), poll('C', 0.8))
    except TimeoutError:
        return 'тайм-аут 0,6 с'

asyncio.run(limited())   # 'тайм-аут 0,6 с'
```

Блокирующую функцию из синхронной библиотеки, которую нельзя ожидать, выполняют в отдельном потоке через `asyncio.to_thread`, не останавливая цикл событий. Так же поступают с чтением и записью обычных файлов: асинхронного доступа к ним у `asyncio` нет, и даже сторонние пакеты вроде `aiofiles` работают через пул потоков. Общее время опроса нескольких приборов с общим тайм-аутом равно времени самого медленного прибора, а не сумме задержек.

### Асинхронная итерация

Протокол итерации имеет асинхронный вариант для источников, следующий элемент которых приходится ожидать: сообщений из сети, отсчётов прибора, строк из базы данных.

| Синхронно | Асинхронно |
|---|---|
| `__iter__`, `__next__` | `__aiter__`, `__anext__` |
| `StopIteration` | `StopAsyncIteration` |
| `for`, `with` | `async for`, `async with` |
| `iter()`, `next()` | `aiter()`, `anext()` (Python 3.10) |
| `def` с `yield` | `async def` с `yield` (Python 3.6) |

Асинхронный итерируемый объект определяет `__aiter__`, асинхронный итератор — `__anext__`, возвращающий ожидаемый объект, а окончание сообщается исключением `StopAsyncIteration`. Цикл `async for` вызывает эти методы и ожидает результат `__anext__`; если источник при этом ожидает данных, цикл событий тем временем выполняет другие задачи, а источник без `await` управление не отдаёт. Асинхронный генератор (PEP 525) — функция `async def` с `yield` — реализует протокол автоматически, как обычный генератор реализует синхронный.

```python
async def readings(dt, n):
    for i in range(n):
        await asyncio.sleep(dt)
        yield round((i + 1) * dt, 1)

async def consume():
    async for t in readings(0.1, 3):
        print('отсчёт', t)       # отсчёт 0.1, отсчёт 0.2, отсчёт 0.3

asyncio.run(consume())
```

Поток отсчётов прибора, поступающих с заданным интервалом, описывается асинхронным генератором, а потребитель обрабатывает отсчёты по мере поступления, не блокируя опрос других устройств. Асинхронное включение `[x async for x in source]` собирает элементы асинхронного источника внутри `async def`.

## Асинхронные фреймворки

Поверх `asyncio` (а иногда и в обход него) сформировалась экосистема. Физику она необходима, когда вокруг готового расчёта требуется построить сервис: принимать данные с прибора, передавать результаты коллегам, обращаться к базе лаборатории. Ниже приведены три характерных представителя.

### Twisted

Один из старейших асинхронных фреймворков, построенный на собственной реализации event-loop.

**Основные концепции:**

1. **Protocol**, описание получения и отправки данных
2. **Factory**, управление созданием объектов протокола
3. **Reactor**, собственная реализация event-loop
4. **Deferred-объекты**, цепочки обратных вызовов

**Пример Deferred-объекта:**

```python
from twisted.internet import defer

def toint(data):
    return int(data)

def increment_number(data):
    return data + 1

def print_result(data):
    print(data)

def handleFailure(f):
    print("OOPS!")

def get_deferred():
    d = defer.Deferred()
    return d.addCallbacks(toint, handleFailure)\
           .addCallbacks(increment_number, handleFailure)\
           .addCallback(print_result)
```

### Aiohttp

Асинхронные HTTP-клиент и сервер, построенные поверх asyncio.

Сервер запрашивает заголовок у внешней службы и возвращает его в верхнем регистре. Сеанс HTTP-клиента создаётся один раз на время жизни приложения. При остановке сервера блок `async with` закрывает его вместе с соединениями.

```python
import aiohttp
from aiohttp import web

client_key = web.AppKey("client", aiohttp.ClientSession)

async def client_context(app):
    timeout = aiohttp.ClientTimeout(total=5)
    async with aiohttp.ClientSession(timeout=timeout) as client:
        app[client_key] = client
        yield

async def index_handler(request):
    client = request.app[client_key]
    try:
        async with client.get("https://fish-text.ru/get",
                              params={"type": "title"}) as response:
            response.raise_for_status()
            # Служба может вернуть JSON с типом text/html.
            data = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
        raise web.HTTPBadGateway() from exc
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        raise web.HTTPBadGateway()
    return web.Response(text=data["text"].upper())

def make_app():
    app = web.Application()
    app.cleanup_ctx.append(client_context)
    app.router.add_get("/", index_handler)
    return app

if __name__ == "__main__":
    web.run_app(make_app(), host="127.0.0.1", port=8080)
```

Пример рассчитан на Python 3.11 и новее, aiohttp 3.9 и новее. Текст преобразуется до создания ответа. К моменту вызова `on_response_prepare` длина тела уже может попасть в заголовок `Content-Length`. При смене регистра может измениться число байтов. Для проверки возьмём букву `ı` без точки. В UTF-8 она занимает два байта, а заглавная `I` — один.

### FastAPI

Современный фреймворк для быстрой разработки API, построенный на Starlette и Pydantic.

**Простой пример API:**

```python
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Простые математические операции")

class Add(BaseModel):
    first_number: int = Field(title='Первое слагаемое')
    second_number: int = Field(0, title='Второе слагаемое')

class Result(BaseModel):
    result: int = Field(title='Результат')

@app.post("/add", response_model=Result)
async def create_item(item: Add):
    return {
        'result': item.first_number + item.second_number
    }
```

## Резюме

Асинхронность не является универсальным ускорителем; это инструмент, предназначенный для задач, в которых программа ожидает. Для расчётов она бесполезна. Одна корутина, надолго занявшая процессор, остановит весь цикл событий вместе с очередью, накопленной к этому моменту: поток по-прежнему один.

Выбор инструмента определяется следующим образом:

* **задача ожидает сеть или прибор** — применяется асинхронность, выигрыш может составлять десятки раз; чтение и запись файлов выносятся в поток через `asyncio.to_thread`, поскольку асинхронного доступа к обычным файлам у `asyncio` нет;
* **задача вычисляет** — применяются процессы (`multiprocessing`), векторизация NumPy или компиляция, разобранные в предыдущих главах;
* **и то и другое** — применяется цикл событий для ожиданий в сочетании с пулом процессов для расчётов через `loop.run_in_executor`.

**Блокирующий вызов в потоке цикла событий задерживает все обслуживаемые этим циклом корутины.** К другим потокам и процессам это ограничение не относится.
