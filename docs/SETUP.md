# Setup Notes

The reproduction was run on Ubuntu 22.04.

## SHADE

The SHADE implementation in `shade/` builds with CMake and depends on the
cryptoTools/libOTe stack used by the original SHADE repository.

Typical build command:

```bash
cd shade
cmake -S . -B build_sv -DCMAKE_BUILD_TYPE=Release
cmake --build build_sv -j4
```

The full-real runner expects a binary equivalent to:

```text
/tmp/shade_repro_ghc/SHADE/build_sv/main
```

## MPC4J PSU Baseline

The MPC4J UPSU baseline uses the MPC4J `ZLP24_PKE_VECTORIZED_PIR` implementation
with Java 17 and native FHE/FourQ libraries.

Server paths used during reproduction:

```text
/tmp/psu_repro_ghc/mpc4j
/tmp/psu_repro_ghc/mpc4j/mpc4j-s2pc-upso/target/mpc4j-s2pc-upso-1.1.5-jar-with-dependencies.jar
/tmp/psu_repro_ghc/mpc4j/mpc4j-native-fhe/cmake-build-release
/tmp/psu_repro_ghc/mpc4j/mpc4j-native-tool/cmake-build-release
/tmp/psu_repro_ghc/local/lib
```

The runner is:

```bash
python3 scripts/run_mpc4j_upsu.py \
  --dataset msmarco \
  --protocol ZLP24_PKE_VECTORIZED_PIR \
  --s-exps 10 \
  --l-exps 11,12,13,14,15,16,17,18 \
  --out-dir /tmp/psu_repro_ghc/results/s10_l18
```

## APSU Baseline

APSU was reproduced from commit:

```text
b2f090fa48ce6121ad174a0291e538a3f0c493db
```

Extra dependencies installed during reproduction:

```bash
sudo apt-get install -y \
  libflatbuffers-dev flatbuffers-compiler libjsoncpp-dev \
  liblog4cplus-dev libzmq3-dev libtclap-dev libssl-dev
```

Additional local builds:

- Kuku v2.1.0 installed under `/tmp/apsu_repro_codex/local`.
- cppzmq installed under `/tmp/apsu_repro_codex/local`.
- libOTe v2.1.0 installed under `/tmp/apsu_repro_codex/libote210_install`
  with `ENABLE_KKRT=ON`, `ENABLE_MR=ON`, `ENABLE_IKNP=ON`,
  `ENABLE_RELIC=ON`, and `ENABLE_SODIUM=OFF`.

APSU build command used:

```bash
cd /tmp/apsu_repro_codex/APSU
rm -rf build
mkdir build
cd build
cmake .. -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_STANDARD=20 \
  -DCMAKE_CXX_FLAGS="-I/usr/include/jsoncpp" \
  -DSEAL_DIR=/tmp/shade_repro_ghc/local/lib/cmake/SEAL-4.1 \
  -DCMAKE_PREFIX_PATH="/tmp/apsu_repro_codex/libote210_install;/tmp/apsu_repro_codex/local;/tmp/shade_repro_ghc/local" \
  -DLIBOTE_PATH=/tmp/apsu_repro_codex/libote210_install \
  -DAPSU_BUILD_CLI=ON
cmake --build . --target sender_cli_ddh receiver_cli_ddh -j4
```

Run the paired FiQA/MS MARCO APSU experiment:

```bash
python3 apsu/run_apsu_fiqa_s_msmarco_l_s10_l18.py
```

