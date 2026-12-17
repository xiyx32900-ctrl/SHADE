import edu.alibaba.mpc4j.common.rpc.Party;
import edu.alibaba.mpc4j.common.rpc.Rpc;
import edu.alibaba.mpc4j.common.rpc.impl.netty.NettyParty;
import edu.alibaba.mpc4j.common.rpc.impl.netty.simple.SimpleNettyRpc;
import edu.alibaba.mpc4j.common.rpc.utils.DataPacket;
import edu.alibaba.mpc4j.common.rpc.utils.DataPacketHeader;
import edu.alibaba.mpc4j.common.tool.EnvType;
import edu.alibaba.mpc4j.s2pc.opf.sqoprf.*;
import edu.alibaba.mpc4j.s2pc.opf.sqoprf.ra17.Ra17ByteEccSqOprfConfig;
import edu.alibaba.mpc4j.s2pc.pir.stdpir.index.vectorized.VectorizedStdIdxPirConfig;
import edu.alibaba.mpc4j.s2pc.pso.psu.PsuFactory;
import edu.alibaba.mpc4j.s2pc.pso.psu.jsz22.Jsz22SfsPsuConfig;
import edu.alibaba.mpc4j.s2pc.upso.upsu.UpsuFactory;
import edu.alibaba.mpc4j.s2pc.upso.upsu.zlp24.Zlp24PkeUpsuConfig;
import org.apache.log4j.BasicConfigurator;
import org.apache.log4j.Level;
import org.apache.log4j.Logger;

import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.*;

/** RAG adapter for the MPC4J v1.1.5 implementations used in Fig. 7. */
public final class Fig7Mpc4jRag {
    private static final HexFormat HEX = HexFormat.of();
    private static final SecureRandom RANDOM = new SecureRandom();
    private static final int ITEM_BYTES = 16;
    private static final long PAYLOAD_TASK = 9;
    private static final int PAYLOAD_PROTOCOL = 926123;
    private static final EnvType ENV = Boolean.getBoolean("fig7.native") ? EnvType.STANDARD : EnvType.STANDARD_JDK;

    private Fig7Mpc4jRag() {}

    private static ByteBuffer tokenKey(String token) {
        if (token.length() != 64) throw new IllegalArgumentException("Expected a SHA-256 token");
        return ByteBuffer.wrap(HEX.parseHex(token, 0, ITEM_BYTES * 2));
    }

    private static Set<ByteBuffer> readTokens(Path path) throws Exception {
        Set<ByteBuffer> tokens = new HashSet<>();
        try (var lines = Files.lines(path)) {
            lines.forEach(token -> {
                if (!tokens.add(tokenKey(token))) throw new IllegalArgumentException("Repeated token key");
            });
        }
        return tokens;
    }

    private record Record(String token, byte[] text) {}

    private static List<Record> readRecords(Path path, Set<ByteBuffer> tokens) throws Exception {
        var records = new ArrayList<Record>();
        var remaining = new HashSet<>(tokens);
        try (var lines = Files.lines(path)) {
            lines.forEach(line -> {
                String[] fields = line.split("\t", -1);
                if (fields.length != 2 || !remaining.remove(tokenKey(fields[0]))) {
                    throw new IllegalArgumentException("Payload token does not match the input");
                }
                records.add(new Record(fields[0], HEX.parseHex(fields[1])));
            });
        }
        if (!remaining.isEmpty()) throw new IllegalArgumentException("Missing payload records");
        return records;
    }

    private static byte[] digest(byte[] prf) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(prf);
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("SHA-256 is unavailable", e);
        }
    }

    private static byte[] crypt(int mode, byte[] key, byte[] nonce, byte[] input) {
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(mode, new SecretKeySpec(key, 0, 16, "AES"), new GCMParameterSpec(128, nonce));
            return cipher.doFinal(input);
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("Cannot process the authenticated record", e);
        }
    }

    private static byte[] pack(Record record, SqOprfKey oprfKey, int width) {
        byte[] secret = digest(oprfKey.getPrf(tokenKey(record.token()).array()));
        byte[] nonce = new byte[12];
        RANDOM.nextBytes(nonce);
        byte[] frame = ByteBuffer.allocate(width)
            .put(record.token().getBytes(StandardCharsets.US_ASCII))
            .putInt(record.text().length).put(record.text()).array();
        byte[] ciphertext = crypt(Cipher.ENCRYPT_MODE, secret, nonce, frame);
        return ByteBuffer.allocate(16 + nonce.length + ciphertext.length)
            .put(secret, 16, 16).put(nonce).put(ciphertext).array();
    }

    private static void receiveRecords(Rpc rpc, SqOprfReceiver oprf, Set<ByteBuffer> novel,
                                       int capacity, DataPacketHeader header, Path output) throws Exception {
        if (novel.size() > capacity) throw new IllegalStateException("Unexpected novel set size");
        var queries = new ArrayList<>(novel);
        while (queries.size() < capacity) {
            byte[] dummy = new byte[ITEM_BYTES + 1];
            RANDOM.nextBytes(dummy);
            queries.add(ByteBuffer.wrap(dummy));
        }
        var oprfOutput = oprf.oprf(queries.stream().map(ByteBuffer::array).toArray(byte[][]::new));
        var wanted = new HashMap<ByteBuffer, Integer>();
        for (int i = 0; i < novel.size(); i++) {
            byte[] secret = digest(oprfOutput.getPrf(i));
            wanted.put(ByteBuffer.wrap(secret, 16, 16), i);
        }
        var payload = rpc.receive(header).getPayload();
        if (payload.size() != capacity) throw new IllegalStateException("Unexpected payload count");
        try (var writer = Files.newBufferedWriter(output)) {
            for (byte[] packed : payload) {
                if (packed.length < 44) throw new IllegalStateException("Truncated encrypted record");
                Integer index = wanted.remove(ByteBuffer.wrap(packed, 0, 16));
                if (index == null) continue;
                byte[] secret = digest(oprfOutput.getPrf(index));
                byte[] nonce = Arrays.copyOfRange(packed, 16, 28);
                byte[] ciphertext = Arrays.copyOfRange(packed, 28, packed.length);
                ByteBuffer frame = ByteBuffer.wrap(crypt(Cipher.DECRYPT_MODE, secret, nonce, ciphertext));
                byte[] tokenBytes = new byte[64];
                frame.get(tokenBytes);
                String token = new String(tokenBytes, StandardCharsets.US_ASCII);
                if (!tokenKey(token).equals(queries.get(index))) {
                    throw new IllegalStateException("Unexpected token in recovered payload");
                }
                int size = frame.getInt();
                if (size < 1 || size > frame.remaining()) throw new IllegalStateException("Invalid record width");
                byte[] text = new byte[size];
                frame.get(text);
                writer.write(token + "\t" + HEX.formatHex(text));
                writer.newLine();
            }
        }
        if (!wanted.isEmpty()) throw new IllegalStateException("Missing novel records");
    }

    private interface UnionQuery {
        Set<ByteBuffer> run() throws Exception;
    }

    private static UnionQuery initializeUnion(String variant, boolean sender, Rpc rpc, Party peer,
                                               Set<ByteBuffer> tokens, int peerSize) throws Exception {
        if (variant.equals("usenix22")) {
            var config = new Jsz22SfsPsuConfig.Builder(false).build();
            config.setEnvType(ENV);
            if (sender) {
                var pto = PsuFactory.createServer(rpc, peer, config);
                pto.setTaskId(1);
                pto.setParallel(true);
                pto.init(tokens.size(), peerSize);
                return () -> {
                    pto.psu(tokens, peerSize, ITEM_BYTES);
                    return Collections.emptySet();
                };
            }
            var pto = PsuFactory.createClient(rpc, peer, config);
            pto.setTaskId(1);
            pto.setParallel(true);
            pto.init(tokens.size(), peerSize);
            return () -> pto.psu(tokens, peerSize, ITEM_BYTES).getUnion();
        }
        if (!variant.equals("ccs24")) throw new IllegalArgumentException("Unknown protocol variant " + variant);
        var config = new Zlp24PkeUpsuConfig.Builder()
            .setStdIdxPirConfig(new VectorizedStdIdxPirConfig.Builder().build()).build();
        config.setEnvType(ENV);
        if (sender) {
            var pto = UpsuFactory.createSender(rpc, peer, config);
            pto.setTaskId(1);
            pto.setParallel(true);
            pto.init(tokens.size(), peerSize);
            return () -> {
                pto.psu(tokens, ITEM_BYTES);
                return Collections.emptySet();
            };
        }
        var pto = UpsuFactory.createReceiver(rpc, peer, config);
        pto.setTaskId(1);
        pto.setParallel(true);
        pto.init(tokens, peerSize, ITEM_BYTES);
        return () -> pto.psu(peerSize).getUnion();
    }

    public static void main(String[] args) throws Exception {
        BasicConfigurator.configure();
        Logger.getRootLogger().setLevel(Level.WARN);
        String variant = args[0];
        int party = Integer.parseInt(args[1]);
        int basePort = Integer.parseInt(args[2]);
        int peerSize = Integer.parseInt(args[4]);
        var local = new NettyParty(party, "party-" + party, "127.0.0.1", basePort + party);
        var peer = new NettyParty(1 - party, "party-" + (1 - party), "127.0.0.1", basePort + (1 - party));
        Rpc rpc = new SimpleNettyRpc(local, Set.of(local, peer));
        try {
            rpc.connect();
            rpc.synchronize();
            rpc.reset();
            long started = System.nanoTime();
            boolean sender = party == 0;
            var tokens = readTokens(Path.of(args[3]));
            var records = sender ? readRecords(Path.of(args[5]), tokens) : Collections.<Record>emptyList();
            int capacity = sender ? tokens.size() : peerSize;
            var runUnion = initializeUnion(variant, sender, rpc, peer, tokens, peerSize);
            var config = new Ra17ByteEccSqOprfConfig.Builder().build();
            config.setEnvType(ENV);
            var header = new DataPacketHeader(PAYLOAD_TASK, PAYLOAD_PROTOCOL, 0, 0, 1);
            long setupEnd;
            long setupBytes;
            if (sender) {
                var oprf = SqOprfFactory.createSender(rpc, peer, config);
                oprf.setTaskId(2);
                oprf.setParallel(true);
                var key = oprf.keyGen();
                oprf.init(capacity, key);
                rpc.synchronize();
                setupEnd = System.nanoTime();
                setupBytes = rpc.getPayloadByteLength();
                runUnion.run();
                oprf.oprf(capacity);
                Collections.shuffle(records, RANDOM);
                int width = 68 + records.stream().mapToInt(record -> record.text().length).max().orElseThrow();
                var payload = records.parallelStream().map(record -> pack(record, key, width)).toList();
                rpc.send(DataPacket.fromByteArrayList(header, payload));
            } else {
                var oprf = SqOprfFactory.createReceiver(rpc, peer, config);
                oprf.setTaskId(2);
                oprf.setParallel(true);
                oprf.init(capacity);
                rpc.synchronize();
                setupEnd = System.nanoTime();
                setupBytes = rpc.getPayloadByteLength();
                var novel = new HashSet<>(runUnion.run());
                novel.removeAll(tokens);
                receiveRecords(rpc, oprf, novel, capacity, header, Path.of(args[6]));
            }
            rpc.synchronize();
            long finished = System.nanoTime();
            System.out.printf(Locale.ROOT, "FIG7_MPC4J %d %.9f %.9f %d %d%n", party,
                (setupEnd - started) / 1e9, (finished - setupEnd) / 1e9,
                setupBytes, rpc.getPayloadByteLength() - setupBytes);
        } catch (Throwable failure) {
            failure.printStackTrace();
            System.exit(2);
        }
        rpc.disconnect();
    }
}
