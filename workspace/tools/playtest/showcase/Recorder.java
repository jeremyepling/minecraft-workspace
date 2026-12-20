package minecraft.showcase;

import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassTransform;
import java.lang.classfile.instruction.ReturnInstruction;
import java.lang.constant.ClassDesc;
import java.lang.constant.MethodTypeDesc;
import java.lang.instrument.ClassFileTransformer;
import java.lang.instrument.Instrumentation;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.ProtectionDomain;
import java.util.function.Consumer;

/** Opt-in JDK 25 agent for the hidden, mapped 26.3 Fabric development client only. */
public final class Recorder implements ClassFileTransformer {
    private static Path output;
    private static long start, next;
    private static final long DELAY = Long.getLong("showcase.delay", 0L) * 1_000_000_000L;
    private static long joined;
    private static volatile boolean failed;
    private static Method target, capture, write;
    private static java.lang.reflect.Field player, renderer;
    private static int count;

    public static void premain(String directory, Instrumentation instrumentation) {
        if (!"hidden".equals(System.getenv("MINECRAFT_PLAYTEST_INPUT"))) return;
        output = Path.of(directory).resolve("frames-" + ProcessHandle.current().pid());
        instrumentation.addTransformer(new Recorder());
    }

    @Override public byte[] transform(ClassLoader loader, String name, Class<?> type,
                                      ProtectionDomain domain, byte[] bytes) {
        if (!"net/minecraft/client/Minecraft".equals(name)) return null;
        var cf = ClassFile.of();
        return cf.transformClass(cf.parse(bytes), ClassTransform.transformingMethodBodies(
                m -> m.methodName().equalsString("runTick") && m.methodType().equalsString("(Z)V"),
                (code, element) -> {
                    if (element instanceof ReturnInstruction) {
                        code.aload(0).invokestatic(ClassDesc.of("minecraft.showcase.Recorder"), "frame",
                                MethodTypeDesc.ofDescriptor("(Ljava/lang/Object;)V"));
                    }
                    code.with(element);
                }));
    }

    public static void frame(Object game) {
        long now = System.nanoTime();
        if (failed || count >= 450 || (count > 0 && now < next)) return;
        try {
            Class<?> mc = game.getClass();
            if (player == null) player = mc.getField("player");
            if (player.get(game) == null) return;
            if (joined == 0) joined = now;
            if (now - joined < DELAY) return;
            if (capture == null) {
                var loader = mc.getClassLoader();
                renderer = mc.getField("gameRenderer");
                target = renderer.getType().getMethod("mainRenderTarget");
                capture = loader.loadClass("net.minecraft.client.Screenshot")
                        .getMethod("takeScreenshot", target.getReturnType(), Consumer.class);
                write = loader.loadClass("com.mojang.blaze3d.platform.NativeImage")
                        .getMethod("writeToFile", Path.class);
                Files.createDirectory(output);
                start = now;
            }
            long ms = (now - start) / 1_000_000;
            if (ms >= 45000) return;
            next = now + 100_000_000;
            count++;
            Path path = output.resolve("frame-" + ms + ".png");
            capture.invoke(null, target.invoke(renderer.get(game)), (Consumer<Object>) image -> {
                try (var owned = (AutoCloseable) image) {
                    write.invoke(owned, path);
                } catch (Exception error) {
                    fail(error);
                }
            });
        } catch (Exception error) {
            fail(error);
        }
    }

    private static void fail(Exception error) {
        failed = true;
        System.err.println("Showcase recorder failed");
        error.printStackTrace();
    }
}
