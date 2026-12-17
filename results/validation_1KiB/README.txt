SHADE | Fixed-size record validation for Reviewer 1, Comment 2

Results
  primary/results.json and the six trial logs are measurements from the original Fig. 7 four-worker executable.
  audit/results.json and two extra trial logs are independent checks with byte counters at four phase boundaries.
  No audit timing enters the medians. The diff in audit-src/counters.patch adds only byte-counter reads and logging.
  Source digests are in source-sha256.txt. See ../../docs/SETUP.md for program and dataset instructions.

Scope
  Ubuntu 24.04.2, Intel Xeon Gold 5318Y, loopback TCP, shared affinity 18-21 (four physical cores), 4 workers.
  The first 2,048 eligible MS MARCO texts match the exact Fig. 7 L11 repository digest. Normalize whitespace and
  lowercase for SHA-256. Use full distinct UTF-8 texts at most 1,024 bytes long. Pad bodies with trailing ASCII
  spaces to 1,024 bytes and verify that the canonical token is unchanged. No text truncation, embedding or compression.
  The output volume includes body padding. Unpadded text totals are recorded separately in results.json.
  One case includes 2,048 deliberately copied MS MARCO records and 30,720 new FiQA texts. The other has 32,768
  new FiQA texts. Each trial uses the same inputs, with new cryptographic randomness. One token and every payload
  byte are checked for each output, irrespective of order. Output hashes use sorted 64-byte token strings and bodies.
  Each phase counter records bytes sent at the application socket layer. TCP/IP link overhead is excluded.
  In each PHASE log line, the first number counts aggregator sends and the second counts contributor sends.
  The masked records take 41,616 x (1,024 + 68) = 45,444,672 bytes, plus 8 bytes in the record transfer counter.
  The remaining 2,794,749 bytes were separately counted, not taken from Table I. The old Table I excludes full
  records and uses a local fixed-block OT benchmark with different framing and counters.

Checks and reproduction
  python3 verify_evidence.py
  This reads the saved counters, hashes and summaries. To rerun the byte-for-byte validation with the original data,
  use Python 3.12 with pyarrow, the four-worker SHADE binary from this repository, and new output directories.
  Set BASE to a folder containing fiqa.jsonl and msmarco.parquet, SRC to the parent of shade/ and apsu/ in
  this repository, BIN to its compiled main executable, and PREFIX to the libOTe CMake prefix path.
  Adjust the affinity mask for an equivalent group of four distinct physical cores if necessary.

  taskset -c 18-21 python3 validate.py "$BASE" "$BIN" new_primary 3
  python3 instrument.py "$SRC" new_audit_src
  cmake -S new_audit_src/shade -B new_audit_build -DSHADE_RAG_ONLY=ON -DCMAKE_PREFIX_PATH="$PREFIX" -DCMAKE_BUILD_TYPE=Release
  cmake --build new_audit_build -j2
  taskset -c 18-21 python3 validate.py "$BASE" new_audit_build/main new_audit 1

  Public texts, compiled executables and per-record outputs are excluded from the archive.
