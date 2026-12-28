// В mdBook 0.4 стандартный фильтр elasticlunr отбрасывает кириллицу.
// Тексты разделов уже есть в том же индексе, в documentStore.
// По ним можно искать и без сервера, в том числе в книге на диске.
(function () {
  "use strict";
  const engine = window.elasticlunr;
  if (!engine || !engine.Index) return;
  const search = engine.Index.prototype.search;
  const cache = new WeakMap();

  function normalize(s) {
    return s.toLowerCase().replace(/ё/g, "е").replace(/\s+/g, " ").trim();
  }

  function sections(docs) {
    if (!cache.has(docs)) {
      cache.set(docs, Object.keys(docs).map(function (ref) {
        const doc = docs[ref];
        const title = normalize(doc.title || "");
        const text = title + " " + normalize(doc.body || "");
        return { ref, doc, title, text };
      }));
    }
    return cache.get(docs);
  }

  engine.Index.prototype.search = function (query) {
    const docs = this.documentStore && this.documentStore.docs;
    if (typeof query !== "string" || !/[а-яё]/i.test(query) || !docs ||
        !this.pipeline || this.pipeline.run(["книга"]).length) {
      return search.apply(this, arguments);
    }

    // Все слова должны встретиться в одном разделе. Совпадения в заголовке
    // показываем первыми. По части слова находятся и другие его окончания.
    const phrase = normalize(query);
    const words = phrase.split(" ");
    const hits = [];
    for (const { ref, doc, title, text } of sections(docs)) {
      if (!words.every(word => text.includes(word))) continue;
      const score = (title === phrase ? 8 : 0) +
                    (title.includes(phrase) ? 4 : 0) +
                    (text.includes(phrase) ? 2 : 0) +
                    words.filter(word => title.includes(word)).length / words.length;
      hits.push({ ref, doc, score });
    }
    return hits.sort((a, b) => b.score - a.score);
  };
})();
