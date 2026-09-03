# APSU Patch Notes

The APSU source needed a few compatibility changes for the Ubuntu 22.04
reproduction environment:

1. Add `cmake/FindZeroMQ.cmake` when CMake cannot find a `ZeroMQ` package
   config for the system `libzmq`.
2. Fall back to `find_program(flatc)` when the imported FlatBuffers target does
   not expose `IMPORTED_LOCATION_RELEASE`.
3. Disable the old static assertion requiring
   `SEAL_THROW_ON_TRANSPARENT_CIPHERTEXT=OFF`.
4. Use uncompressed SEAL serialization when the linked SEAL build does not
   expose `compr_mode_type::zstd`.
5. Fix a C++20 accumulation lambda in `receiver_db.cpp`.

The patched full-file snapshots are included as:

- `bin_bundle.cpp.patched`
- `receiver_db.cpp.patched`

They are provided as patch context, not as a replacement for the upstream APSU
repository license.

