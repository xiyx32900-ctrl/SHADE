# Applying the APSU patches

Apply both `*.patch` files once to the [pinned upstream checkout](../README.md) with `git apply`. Copy [FindZeroMQ.cmake](../FindZeroMQ.cmake) to its `cmake` directory. See the [complete build commands](../../docs/SETUP.md#shade-and-apsu).

* [build-compatibility.patch](build-compatibility.patch) updates FlatBuffers discovery, references the distro JsonCpp target, adapts a C++20 accumulation lambda and uses uncompressed SEAL serialization. Build SEAL with `SEAL_THROW_ON_TRANSPARENT_CIPHERTEXT=OFF` and compression disabled.
* [rag-benchmark.patch](rag-benchmark.patch) adds configurable ports, application byte counters and phase timers, and carries complete padded records through the DDH retrieval path. Enable the `APSU_RAG_BENCHMARK` definition and include [rag_records.h](../rag_records.h).

The `*.patched` snapshots and the standalone CMake context file in the parent folder are legacy references. Applying them on top of the release patches may overwrite changes. The upstream project retains its original license.
