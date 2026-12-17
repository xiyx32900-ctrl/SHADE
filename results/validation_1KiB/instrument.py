"""Add phase boundaries to an isolated copy of the Fig. 7 SHADE source."""
import hashlib, shutil, sys, difflib
from pathlib import Path
src, dst = [Path(a).resolve() for a in sys.argv[1:]]
assert hashlib.sha256((src/'shade'/'RagBenchmark.h').read_bytes()).hexdigest()=='16e9e3199734bd53d8594d223d4ad99112fe2b2d7b8e13a973c35eb209e5bd46'
assert src!=dst
shutil.copytree(src/'shade',dst/'shade')
(dst/'apsu').mkdir()
shutil.copy2(src/'apsu'/'rag_records.h',dst/'apsu')
h=dst/'shade'/'RagBenchmark.h'
s=h.read_text()
orig=s
for marker,name in [
    ('    auto setupEnd = Clock::now();','Setup'),
    ('    std::vector<u8> unmatched(rho);','Cipher'),
    ('    const rag::Bytes empty(payloads.width);','OT'),
    ('    std::ofstream output(cmd.get<std::string>("output"));','Records')]:
    assert s.count(marker)==1
    s=s.replace(marker,'    const auto a'+name+' = sockets[0].bytesSent(), c'+name+' = sockets[1].bytesSent();\n'+marker)
f='    std::cout << "RAG_SHADE_WORKERS "'
assert s.count(f)==1
s=s.replace(f,r'''    std::cout << "PHASE setup " << aSetup << ' ' << cSetup << '\n'
              << "PHASE ciphertexts " << aCipher-aSetup << ' ' << cCipher-cSetup << '\n'
              << "PHASE ot " << aOT-aCipher << ' ' << cOT-cCipher << '\n'
              << "PHASE records " << aRecords-aOT << ' ' << cRecords-cOT << '\n'
              << "FRAMES " << rho << ' ' << payloads.width << ' ' << rag::headerSize << '\n';
'''+f)
h.write_text(s)
(dst/'counters.patch').write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),fromfile='a/shade/RagBenchmark.h',tofile='b/shade/RagBenchmark.h')))
