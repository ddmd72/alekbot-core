      /* ── The index restore's archive reader (docs: user_cabinet README "Import") ───────────────────────────────
         The export ZIP (src/utils/zip_stream.py: deflated entries with data descriptors, declared zip64; zip64 end
         records when the archive is that large) is read here, in the browser, straight from the chosen file: the
         central directory from its tail, then only the eight files the restore uses, each inflated with the native
         `DecompressionStream("deflate-raw")` (or taken as is when stored) and split into JSON Lines while it streams.
         `importRequests` turns them into the bodies of POST /api/user/import/batch, in order: the confirmed people list,
         the profile answers, facts, mail, the mail state, transcripts. No DOM, no fetch: cabinet-consents.js sends them, and the tests run this file under node. */
      const IMPORT_FILES = ["manifest.json", "mail/indexing_state.jsonl", "mail/indexed_emails.jsonl",
        "drive/index_records.jsonl", "drive/transcripts.jsonl", "memory/confirmed_people.jsonl",
        "memory/profile_answers.jsonl", "memory/facts.jsonl"];
      const IMPORT_FACTS_LINES = 200;                    // the route's IMPORT_FACTS_BATCH_LINES (each fact is embedded again)
      const _FACT_VECTORS = ["vector", "tags_vector", "metadata_vector", "label_vector"];
      const IMPORT_BATCH_BYTES = 4 * 1024 * 1024;        // half the route's cap (IMPORT_BATCH_CAP_BYTES, 8 MiB)
      const IMPORT_BATCH_LINES = 500;                    // the route's IMPORT_BATCH_MAX_LINES
      const IMPORT_RECORD_CAP_BYTES = 8 * 1024 * 1024 - 256 * 1024;   // one record a single request can still carry

      const _ZIP_U32 = 0xffffffff;
      const _utf8 = new TextEncoder();

      function _zipU64(view, at) {
        return Number(view.getBigUint64(at, true));
      }

      async function _zipBytes(blob, start, end) {
        return new DataView(await blob.slice(start, end).arrayBuffer());
      }

      // name -> { name, method, compressedSize, size, localOffset } for every entry of the central directory.
      async function zipEntries(blob) {
        const tailStart = Math.max(0, blob.size - (0xffff + 22));
        const tail = await _zipBytes(blob, tailStart, blob.size);
        let eocd = -1;
        for (let i = tail.byteLength - 22; i >= 0; i--) {
          if (tail.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
        }
        if (eocd < 0) throw new Error("not a ZIP archive");
        let count = tail.getUint16(eocd + 10, true);
        let cdSize = tail.getUint32(eocd + 12, true);
        let cdOffset = tail.getUint32(eocd + 16, true);
        const locator = eocd - 20;
        if (locator >= 0 && tail.getUint32(locator, true) === 0x07064b50) {      // the zip64 end of central directory
          const at = _zipU64(tail, locator + 8);
          const end64 = await _zipBytes(blob, at, at + 56);
          if (end64.getUint32(0, true) !== 0x06064b50) throw new Error("a broken zip64 end record");
          count = _zipU64(end64, 32);
          cdSize = _zipU64(end64, 40);
          cdOffset = _zipU64(end64, 48);
        }
        const cd = await _zipBytes(blob, cdOffset, cdOffset + cdSize);
        const entries = new Map();
        let p = 0;
        for (let n = 0; n < count; n++) {
          if (cd.getUint32(p, true) !== 0x02014b50) throw new Error("a broken central directory");
          const method = cd.getUint16(p + 10, true);
          let compressedSize = cd.getUint32(p + 20, true);
          let size = cd.getUint32(p + 24, true);
          const nameLength = cd.getUint16(p + 28, true);
          const extraLength = cd.getUint16(p + 30, true);
          const commentLength = cd.getUint16(p + 32, true);
          let localOffset = cd.getUint32(p + 42, true);
          const name = new TextDecoder().decode(new Uint8Array(cd.buffer, cd.byteOffset + p + 46, nameLength));
          let e = p + 46 + nameLength;
          const extraEnd = e + extraLength;
          while (e + 4 <= extraEnd) {                       // the zip64 extra: only the fields marked 0xFFFFFFFF, in order
            const id = cd.getUint16(e, true);
            const length = cd.getUint16(e + 2, true);
            if (id === 0x0001) {
              let q = e + 4;
              if (size === _ZIP_U32) { size = _zipU64(cd, q); q += 8; }
              if (compressedSize === _ZIP_U32) { compressedSize = _zipU64(cd, q); q += 8; }
              if (localOffset === _ZIP_U32) { localOffset = _zipU64(cd, q); q += 8; }
            }
            e += 4 + length;
          }
          entries.set(name, { name, method, compressedSize, size, localOffset });
          p = extraEnd + commentLength;
        }
        return entries;
      }

      // The entry's bytes, inflated, as a stream of Uint8Array chunks.
      async function zipEntryStream(blob, entry) {
        const local = await _zipBytes(blob, entry.localOffset, entry.localOffset + 30);
        if (local.getUint32(0, true) !== 0x04034b50) throw new Error("a broken local header");
        const start = entry.localOffset + 30 + local.getUint16(26, true) + local.getUint16(28, true);
        const raw = blob.slice(start, start + entry.compressedSize).stream();
        if (entry.method === 0) return raw;
        if (entry.method === 8) return raw.pipeThrough(new DecompressionStream("deflate-raw"));
        throw new Error(`unsupported ZIP method ${entry.method}`);
      }

      // The entry's non-empty lines, one string each, while it inflates; `onBytes(n)` hears every inflated chunk.
      async function* zipEntryLines(blob, entry, onBytes) {
        const reader = (await zipEntryStream(blob, entry)).getReader();
        const decoder = new TextDecoder("utf-8");
        let rest = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          if (onBytes) onBytes(value.byteLength);
          rest += decoder.decode(value, { stream: true });
          const lines = rest.split("\n");
          rest = lines.pop();
          for (const line of lines) if (line.trim()) yield line;
        }
        rest += decoder.decode();
        if (rest.trim()) yield rest;
      }

      async function zipEntryText(blob, entry) {
        const parts = [];
        for await (const line of zipEntryLines(blob, entry)) parts.push(line);
        return parts.join("\n");
      }

      // Consecutive lines grouped under both limits: { lines, oversized } with `oversized` the records too large for
      // any request, left out and counted.
      async function* importBatches(lines, maxBytes = IMPORT_BATCH_BYTES, maxLines = IMPORT_BATCH_LINES,
                                    recordCap = IMPORT_RECORD_CAP_BYTES) {
        let batch = [], bytes = 0, oversized = 0;
        for await (const line of lines) {
          const size = _utf8.encode(JSON.stringify(line)).length + 1;
          if (size > recordCap) { oversized++; continue; }
          if (batch.length && (bytes + size > maxBytes || batch.length >= maxLines)) {
            yield { lines: batch, oversized };
            batch = []; bytes = 0; oversized = 0;
          }
          batch.push(line);
          bytes += size;
        }
        if (batch.length || oversized) yield { lines: batch, oversized };
      }

      // content key -> the archived connection ids whose index records name it (drive/index_records.jsonl).
      async function transcriptMapping(lines) {
        const mapping = {};
        for await (const line of lines) {
          const data = (JSON.parse(line) || {}).data || {};
          const key = data.transcript_key, connection = data.connection_id;
          if (typeof key !== "string" || !key || typeof connection !== "string") continue;
          if (!mapping[key]) mapping[key] = [];
          if (!mapping[key].includes(connection)) mapping[key].push(connection);
        }
        return mapping;
      }

      // A fact line without its vectors: the server embeds every fact again, so they would only cost upload bytes.
      // A line that is no JSON object goes as it is (the server counts it invalid).
      function _stripFactVectors(line) {
        try {
          const record = JSON.parse(line);
          if (!record || typeof record !== "object" || !record.data || typeof record.data !== "object") return line;
          for (const field of _FACT_VECTORS) delete record.data[field];
          return JSON.stringify(record);
        } catch { return line; }
      }

      async function* _strippedFacts(lines) {
        for await (const line of lines) yield _stripFactVectors(line);
      }

      function _contentKey(line) {
        try { return ((JSON.parse(line) || {}).data || {}).content_key; } catch { return undefined; }
      }

      // The parts a restore can bring back and the files each one reads. "mail" is the mail documents and the mail state;
      // "facts" is memory: the confirmed people list, the profile answers and the facts.
      const IMPORT_PART_FILES = {
        facts: ["memory/confirmed_people.jsonl", "memory/profile_answers.jsonl", "memory/facts.jsonl"],
        mail: ["mail/indexing_state.jsonl", "mail/indexed_emails.jsonl"],
        transcripts: ["drive/index_records.jsonl", "drive/transcripts.jsonl"],
      };
      const IMPORT_DEFAULT_PARTS = ["mail", "transcripts"];   // what a caller that names no parts gets: never the facts

      // The manifest and the record counts of the restorable files: { manifest, counts: { facts, mail, transcripts } }.
      // Only the central directory and manifest.json are read.
      async function archiveOverview(blob) {
        if (typeof blob.ready === "function") await blob.ready();
        const entries = await zipEntries(blob);
        if (!entries.has("manifest.json")) throw new Error("no manifest.json");
        const manifest = JSON.parse(await zipEntryText(blob, entries.get("manifest.json")));
        const records = {};
        for (const f of Array.isArray(manifest.files) ? manifest.files : []) {
          if (f && typeof f.name === "string" && Number.isSafeInteger(f.records)) records[f.name] = f.records;
        }
        return { manifest, counts: { facts: records["memory/facts.jsonl"] || 0, mail: records["mail/indexed_emails.jsonl"] || 0,
                                     transcripts: records["drive/transcripts.jsonl"] || 0 } };
      }

      // Every request of the restore, in order: { part, body, oversized }. `body` is null for a batch made only of
      // records too large to send. `parts` (an array or Set of "facts", "mail", "transcripts") is what to restore;
      // without it only mail and transcripts, never memory. Files of unselected parts are not read. Memory comes first:
      // "facts" sends the confirmed people list and the profile answers (one batch of the file's one line each, when
      // the archive has it), then the facts, so a fact naming a listed person finds the list in place.
      // `onProgress(fraction)` follows the inflated bytes of the files read.
      async function* importRequests(blob, onProgress, parts = IMPORT_DEFAULT_PARTS) {
        const chosen = new Set(parts);
        if (typeof blob.ready === "function") await blob.ready();     // an encrypted archive: its last chunk first
        const entries = await zipEntries(blob);
        if (!entries.has("manifest.json")) throw new Error("no manifest.json");
        const manifest = JSON.parse(await zipEntryText(blob, entries.get("manifest.json")));
        const wanted = new Set(Object.keys(IMPORT_PART_FILES).filter((p) => chosen.has(p)).flatMap((p) => IMPORT_PART_FILES[p]));
        const files = IMPORT_FILES.filter((name) => wanted.has(name) && entries.has(name));
        const total = files.reduce((sum, name) => sum + entries.get(name).size, 0) || 1;
        let done = 0;
        const progress = (n) => { done += n; if (onProgress) onProgress(Math.min(1, done / total)); };
        const lines = (name) => zipEntryLines(blob, entries.get(name), progress);

        for (const [part, name] of [["confirmed_people", "memory/confirmed_people.jsonl"],
                                    ["profile_answers", "memory/profile_answers.jsonl"]]) {
          if (!chosen.has("facts") || !entries.has(name)) continue;
          let first = null;
          for await (const line of lines(name)) { if (first === null) first = line; }   // one document: one line
          if (first !== null) yield { part, oversized: 0, body: { manifest, part, lines: [first] } };
        }
        if (chosen.has("facts") && entries.has("memory/facts.jsonl")) {
          for await (const batch of importBatches(_strippedFacts(lines("memory/facts.jsonl")),
                                                  IMPORT_BATCH_BYTES, IMPORT_FACTS_LINES)) {
            yield { part: "facts", oversized: batch.oversized,
                    body: batch.lines.length ? { manifest, part: "facts", lines: batch.lines } : null };
          }
        }
        const stateLines = [];
        if (chosen.has("mail") && entries.has("mail/indexing_state.jsonl")) for await (const line of lines("mail/indexing_state.jsonl")) stateLines.push(line);
        const states = stateLines.slice(0, IMPORT_BATCH_LINES);   // the server picks the mail provider's line
        if (chosen.has("mail") && entries.has("mail/indexed_emails.jsonl")) {
          for await (const batch of importBatches(lines("mail/indexed_emails.jsonl"))) {
            yield { part: "mail", oversized: batch.oversized,
                    body: batch.lines.length ? { manifest, part: "mail", lines: batch.lines, states } : null };
          }
        }
        if (chosen.has("mail") && stateLines.length) {
          yield { part: "mail_state", oversized: 0, body: { manifest, part: "mail_state", lines: states } };
        }
        if (chosen.has("transcripts") && entries.has("drive/transcripts.jsonl")) {
          const mapping = entries.has("drive/index_records.jsonl") ? await transcriptMapping(lines("drive/index_records.jsonl")) : {};
          for await (const batch of importBatches(lines("drive/transcripts.jsonl"))) {
            const subset = {};
            for (const line of batch.lines) {
              const key = _contentKey(line);
              if (typeof key === "string" && mapping[key]) subset[key] = mapping[key];
            }
            yield { part: "transcripts", oversized: batch.oversized,
                    body: batch.lines.length ? { manifest, part: "transcripts", lines: batch.lines, mapping: subset } : null };
          }
        }
      }
