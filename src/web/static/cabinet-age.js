      /* ── Encrypted archives (docs: user_cabinet README "Import"). The browser never decrypts: the server opens an
         age file with the passphrase (POST /api/user/import/decrypt/open) and then decrypts it in slices
         (POST /api/user/import/decrypt/chunks); the answers are plaintext bytes. `AgeBlobView` stands in for the
         Blob that cabinet-zip.js reads: it has `size` and `slice(a, b)` whose result has `arrayBuffer()` and
         `stream()`, and fetches only the chunks a slice covers.

         The rule that matters: the file must not be silently shortened. The FIRST request a view makes is its LAST
         chunk, alone, with final="1" (the server accepts a final chunk only when it really ends the stream); only
         after it succeeds is the plaintext size known and anything else read, every other request carries
         final="0". A file cut at a chunk border, or one with no payload at all, is therefore refused whole.
         The payload key lives in this object and the caller's run only: it is never stored, logged or put in an
         error. No DOM; the fetch is handed in, so the tests run this file under node. */
      const AGE_MAGIC = "age-encryption.org/v1\n";
      const AGE_RUN_CHUNKS = 100;                       // the route's limit: whole sealed chunks per request, 8 MiB in all
      const AGE_HEAD_BYTES = 4096;                      // what POST .../decrypt/open reads of the file's start

      // A refusal of the server: `code` is its `error` (a short lowercase word), never the key or the passphrase.
      class AgeRefusal extends Error {
        constructor(code, status) {
          super(`encrypted archive refused: ${code}`);
          this.name = "AgeRefusal";
          this.code = code;
          this.status = status;
        }
      }

      async function _ageRefusal(res) {
        let code = "";
        try { code = String((await res.json()).error || ""); } catch { code = ""; }
        return new AgeRefusal(/^[a-z_]{1,40}$/.test(code) ? code : "failed", res.status);
      }

      // True when the file starts with the age header's first line.
      async function ageIsEncrypted(file) {
        if (!file || file.size < AGE_MAGIC.length) return false;
        const head = new Uint8Array(await file.slice(0, AGE_MAGIC.length).arrayBuffer());
        return new TextDecoder().decode(head) === AGE_MAGIC;
      }

      // POST .../decrypt/open: { key, payloadOffset, chunkSize, sealedChunkSize }, or an AgeRefusal.
      async function ageOpen(file, passphrase, fetchFn) {
        const form = new FormData();
        form.append("passphrase", passphrase);
        form.append("head", file.slice(0, AGE_HEAD_BYTES), "head");
        const res = await fetchFn("/api/user/import/decrypt/open", { method: "POST", body: form });
        if (res.status !== 200) throw await _ageRefusal(res);
        const o = await res.json();
        const whole = (n) => Number.isSafeInteger(n) && n > 0;
        if (typeof o.payload_key !== "string" || !o.payload_key || !Number.isSafeInteger(o.payload_offset)
            || o.payload_offset < 0 || !whole(o.chunk_size) || !whole(o.sealed_chunk_size)) {
          throw new AgeRefusal("failed", 200);
        }
        return { key: o.payload_key, payloadOffset: o.payload_offset, chunkSize: o.chunk_size,
                 sealedChunkSize: o.sealed_chunk_size };
      }

      class AgeBlobView {
        // `opened` is what ageOpen returned; `fetchFn(path, init)` is fetch-shaped (the page passes authFetch).
        constructor(file, opened, fetchFn) {
          this._file = file;
          this._o = opened;
          this._fetch = fetchFn;
          this._size = null;
          this._tail = null;                            // the last chunk's plaintext, kept from the first request
          this._cache = null;                           // the last run: { first, last, bytes }
          this._ready = null;
          const payload = file.size - opened.payloadOffset;
          this._count = payload <= 0 ? 1 : Math.ceil(payload / opened.sealedChunkSize);   // never 0
        }

        // The first request: the last chunk alone, final="1". Memoised; a refusal rejects every later call too.
        ready() {
          if (!this._ready) this._ready = this._readTail();
          return this._ready;
        }

        get size() {
          if (this._size === null) throw new Error("the encrypted archive was not opened yet");
          return this._size;
        }

        slice(start, end) {
          return new _AgeSlice(this, start, end);
        }

        async _post(first, final, sealed) {
          const form = new FormData();
          form.append("key", this._o.key);
          form.append("first_index", String(first));
          form.append("final", final ? "1" : "0");
          form.append("sealed", sealed, "sealed");
          const res = await this._fetch("/api/user/import/decrypt/chunks", { method: "POST", body: form });
          if (res.status !== 200) throw await _ageRefusal(res);
          return new Uint8Array(await res.arrayBuffer());
        }

        _sealed(first, last) {                          // whole sealed chunks first..last of the file
          const o = this._o;
          return this._file.slice(o.payloadOffset + first * o.sealedChunkSize,
                                  o.payloadOffset + (last + 1) * o.sealedChunkSize);
        }

        async _readTail() {
          const n = this._count, C = this._o.chunkSize;
          const sealed = n === 1 && this._file.size <= this._o.payloadOffset
            ? new Blob([]) : this._sealed(n - 1, n - 1);
          const plain = await this._post(n - 1, true, sealed);
          if (plain.length > C || (n > 1 && plain.length === 0)) throw new AgeRefusal("cannot_decrypt", 200);
          this._tail = plain;
          this._size = (n - 1) * C + plain.length;
        }

        // Chunks first..last, none of them the final one, as one run of plaintext (the last run is kept).
        async _run(first, last) {
          const c = this._cache, C = this._o.chunkSize;
          if (c && c.first <= first && c.last >= last) return c;
          const bytes = await this._post(first, false, this._sealed(first, last));
          if (bytes.length !== (last - first + 1) * C) throw new AgeRefusal("cannot_decrypt", 200);
          this._cache = { first, last, bytes };
          return this._cache;
        }

        // The plaintext bytes [start, end) as one Uint8Array.
        async _bytes(start, end) {
          await this.ready();
          const C = this._o.chunkSize, n = this._count;
          end = Math.min(end, this._size);
          if (!(start < end)) return new Uint8Array(0);
          const out = new Uint8Array(end - start);
          let i = Math.floor(start / C);
          const lastChunk = Math.floor((end - 1) / C);
          while (i <= lastChunk) {
            let piece, pieceStart;
            if (i === n - 1) {
              piece = this._tail; pieceStart = i * C; i = lastChunk + 1;
            } else {
              const to = Math.min(lastChunk, n - 2, i + AGE_RUN_CHUNKS - 1);
              const run = await this._run(i, to);
              piece = run.bytes; pieceStart = run.first * C; i = to + 1;
            }
            const from = Math.max(start, pieceStart), upto = Math.min(end, pieceStart + piece.length);
            if (from < upto) out.set(piece.subarray(from - pieceStart, upto - pieceStart), from - start);
          }
          return out;
        }
      }

      class _AgeSlice {
        constructor(view, start, end) {
          this._view = view;
          this._start = Math.max(0, start);
          this._end = end;
        }

        async arrayBuffer() {
          const bytes = await this._view._bytes(this._start, this._end);
          return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
        }

        // One run of at most AGE_RUN_CHUNKS chunks per pull, so a large entry is never held whole.
        stream() {
          const view = this._view, C = view._o.chunkSize;
          let at = this._start;
          const stop = this._end;
          return new ReadableStream({
            async pull(controller) {
              await view.ready();
              const end = Math.min(stop, view.size);
              if (at >= end) { controller.close(); return; }
              const next = Math.min(end, (Math.floor(at / C) + AGE_RUN_CHUNKS) * C);
              controller.enqueue(await view._bytes(at, next));
              at = next;
            },
          });
        }
      }

      /* A new passphrase: 16 random bytes as RFC 4648 base32, lowercase, no padding (26 characters), in groups of 4. */
      function agePassphrase() {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        const alphabet = "abcdefghijklmnopqrstuvwxyz234567";
        let bits = 0, acc = 0, text = "";
        for (const b of bytes) {
          acc = (acc << 8) | b; bits += 8;
          while (bits >= 5) { text += alphabet[(acc >>> (bits - 5)) & 31]; bits -= 5; }
          acc &= (1 << bits) - 1;
        }
        if (bits > 0) text += alphabet[(acc << (5 - bits)) & 31];
        return text.match(/.{1,4}/g).join("-");
      }
