# Reproduce the evaluation

Run commands from the repository root on Linux. The reference system used x86-64 Ubuntu 24.04, Intel Xeon Gold 5318Y, Python 3.12, C++20, Java 17 and Maven 3.9.9. A fresh run requires the upstream datasets and native dependencies. To verify the saved measurements without building anything, use the [quick check](../README.md#check-the-published-results).

## Working directories and dependencies

Use absolute paths and a fresh working directory without spaces. The examples use Bash.

```bash
export ROOT="$PWD"
export WORK="$ROOT/build/reproduction"
export PREFIX="$WORK/prefix"
mkdir -p "$WORK" "$PREFIX"
export CMAKE_PREFIX_PATH="$PREFIX"
export LD_LIBRARY_PATH="$PREFIX/lib:$PREFIX/lib64:${LD_LIBRARY_PATH:-}"
python3 -m pip install requests pyarrow reportlab
```

Use a C++20 toolchain with CMake, OpenMP, OpenSSL, libdivide, Boost (reference 1.84.0 with system, thread and regex), FlatBuffers with `flatc`, JsonCpp, log4cplus, ZeroMQ and cppzmq. For MPC4J install the JDK, GMP, NTL and libsodium development packages. Set `JAVA_HOME` to your JDK 17 installation. The upstream packages require internet access during dependency fetching.

Install [Microsoft SEAL 4.1.1](https://github.com/microsoft/SEAL/tree/v4.1.1), [Kuku 2.1.0](https://github.com/microsoft/Kuku/tree/v2.1.0) and [libOTe 2.1.0](https://github.com/osu-crypto/libOTe/tree/5e4a68f56496bd52729991638c714098cb5a3294) under `$PREFIX`. Once their sources are available at `$WORK/SEAL`, `$WORK/Kuku` and `$WORK/libOTe`, the relevant reference options are

```bash
cmake -S "$WORK/SEAL" -B "$WORK/seal-build" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" -DSEAL_BUILD_DEPS=OFF -DSEAL_USE_MSGSL=OFF \
  -DSEAL_USE_ZLIB=OFF -DSEAL_USE_ZSTD=OFF -DSEAL_THROW_ON_TRANSPARENT_CIPHERTEXT=OFF
cmake -S "$WORK/Kuku" -B "$WORK/kuku-build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX"
cmake -S "$WORK/libOTe" -B "$WORK/ote-build" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" -DFETCH_AUTO=ON -DENABLE_BOOST=ON \
  -DENABLE_RELIC=ON -DENABLE_SIMPLESTOT=ON -DENABLE_MR=ON -DENABLE_KKRT=ON \
  -DENABLE_IKNP=ON -DENABLE_LDPC=ON -DENABLE_SILENT_VOLE=ON -DENABLE_SILENTOT=ON \
  -DENABLE_BITPOLYMUL=OFF
for name in seal kuku ote; do
  cmake --build "$WORK/$name-build" -j4 && cmake --install "$WORK/$name-build"
done
```

The libOTe tag is `2.1.0`. Its CMake project metadata reports 2.2.0. Use the linked source revision, including its submodules.

## SHADE and APSU

```bash
cmake -S shade -B "$WORK/shade-build" -DCMAKE_BUILD_TYPE=Release -DSHADE_RAG_ONLY=ON
cmake --build "$WORK/shade-build" -j4
export SHADE_BIN="$WORK/shade-build/main"

git clone https://github.com/real-world-cryptography/APSU.git "$WORK/APSU"
git -C "$WORK/APSU" checkout --detach b2f090fa48ce6121ad174a0291e538a3f0c493db
git -C "$WORK/APSU" apply --check "$ROOT"/apsu/patches/*.patch
git -C "$WORK/APSU" apply "$ROOT"/apsu/patches/*.patch
cp apsu/FindZeroMQ.cmake "$WORK/APSU/cmake/"
cmake -S "$WORK/APSU" -B "$WORK/apsu-build" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_STANDARD=20 -DAPSU_BUILD_CLI=ON -DLIBOTE_PATH="$PREFIX" \
  -DCMAKE_CXX_FLAGS="-DAPSU_RAG_BENCHMARK -I$ROOT/apsu -I/usr/include/jsoncpp"
cmake --build "$WORK/apsu-build" --target sender_cli_ddh receiver_cli_ddh -j4
export APSU_BIN="$WORK/apsu-build/bin"
```

The shared record header is in `apsu/rag_records.h`. Keep it beside the SHADE source tree. [APSU details](../apsu/README.md) describe the original implementation, build changes, retrieval adapter and timers. The RAG-only executable accepts `-shade_rag`. The [older fixed-block source](https://github.com/xiyx32900-ctrl/SHADE/tree/5148fb84d891f83d9d0071200132381ee310c881/shade) was used for the archived Table I counters.

## MPC4J

Use [MPC4J v1.1.5](https://github.com/alibaba-edu/mpc4j/tree/v1.1.5) for both Java baselines. Build its native FourQ dependency as described in [the upstream instructions](https://github.com/alibaba-edu/mpc4j/tree/v1.1.5/mpc4j-native-fourq) and make it visible to the linker. Use the same SEAL 4.1 installation for native FHE. Adapt library search paths if installed outside the system or prefix directories.

```bash
export MPC="$WORK/mpc4j"
git clone --depth 1 --branch v1.1.5 https://github.com/alibaba-edu/mpc4j.git "$MPC"
git -C "$MPC" apply --check "$ROOT"/scripts/mpc4j-v1.1.5-jsz22-sfs-bin-capacity.patch
git -C "$MPC" apply "$ROOT"/scripts/mpc4j-v1.1.5-jsz22-sfs-bin-capacity.patch
mvn -f "$MPC/pom.xml" -pl mpc4j-s2pc-pso,mpc4j-s2pc-upso -am -DskipTests package
for name in tool fhe; do
  cmake -S "$MPC/mpc4j-native-$name" -B "$WORK/native-$name" -DCMAKE_BUILD_TYPE=Release
  cmake --build "$WORK/native-$name" -j4
done
PSO="$MPC/mpc4j-s2pc-pso/target/mpc4j-s2pc-pso-1.1.5-jar-with-dependencies.jar"
UPSO="$MPC/mpc4j-s2pc-upso/target/mpc4j-s2pc-upso-1.1.5-jar-with-dependencies.jar"
mkdir -p "$WORK/classes"
javac --enable-preview --release 17 --add-modules jdk.incubator.vector -cp "$PSO:$UPSO" \
  -d "$WORK/classes" scripts/Fig7Mpc4jRag.java
export JAVA_CP="$WORK/classes:$PSO:$UPSO"
export NATIVE_LIBS="$WORK/native-tool:$WORK/native-fhe:$PREFIX/lib:$PREFIX/lib64"
```

JSZ22_SFS uses the non-silent defaults, a three-hash cuckoo table and the [two-sided padding patch](../scripts/mpc4j-v1.1.5-jsz22-sfs-bin-capacity.patch). ZLP24_PKE uses compressed ECC encoding, H3_SPARSE_CLUSTER_BLAZE_GCT and vectorized PIR with polynomial degree 8192 and a 28-bit plaintext modulus. Both use the native backend and the [same retrieval adapter](../scripts/Fig7Mpc4jRag.java).

## Input files

Obtain [FiQA-2018 from BEIR](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/fiqa.zip) and [the first MS MARCO passage shard](https://huggingface.co/datasets/sentence-transformers/msmarco-corpus/tree/main/passage) under their respective terms. Place `fiqa/corpus.jsonl` and `passage/train-00000-of-00007.parquet` in `$ROOT/data` under the names below. Verify SHA-256 before running. The launcher also checks the exact ordered token digests for each case.

| File | Reference SHA-256 |
|---|---|
| fiqa.zip | `32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02` |
| fiqa.jsonl | `ff593e4df9933955dc3af83be0c3fa28ac7465f627e08c2e53593e734d506517` |
| msmarco.parquet | `03f02f68e1bbae18fa49d84921ab882ac978135566d06da13b5fa1bb8dcf1502` |

## Run the four implementations

Select four logical CPUs on four distinct physical cores allowed by your host. The mask is shared by the two roles. Use an unused output directory. The launcher checks the controlled-overlap case first and then processes L11 through L18. It runs three trials per case and implementation, recording a trial only after checking the recovered records. CPU times and elapsed times vary across machines.

```bash
export FIQA="$ROOT/data/fiqa.jsonl" MSMARCO="$ROOT/data/msmarco.parquet"
lscpu -e=CPU,CORE,SOCKET
export CORES=2-5  # adjust to the host
bash scripts/run_fig7.sh "$ROOT/runs/replication"
```

The launcher saves data to `cases/`, `paired/` and `external/` under the run directory. These folders contain corpus text. Keep them private. To re-extract the numerical results from a complete run, use

```bash
RUN="$ROOT/runs/replication"
python3 scripts/collect_fig7.py "$RUN" > "$RUN/export.json"
python3 scripts/reproduce.py --trials "$RUN/export.json" --out "$RUN/check"
python3 scripts/plot_figures.py "$RUN/plots" --summary "$RUN/check/fig7/summary.csv"
```

The plotting script reads the archived fixed-block estimates for Figs. 5 and 6 and the specified summary for Fig. 7. The axes are fixed to the publication ranges. If a fresh measurement lies outside them, adjust `axis_config` rather than clipping the data.

For the separate fixed-width validation, follow [these commands](../results/validation_1KiB/README.txt). Set `BASE=$ROOT/data`, `BIN=$SHADE_BIN` and `SRC=$ROOT` before changing into the validation directory. The two instrumented runs verify the byte breakdown only.
