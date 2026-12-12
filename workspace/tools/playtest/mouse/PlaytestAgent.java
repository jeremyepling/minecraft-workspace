package minecraft.playtest;

import java.lang.instrument.ClassFileTransformer;
import java.lang.instrument.Instrumentation;
import java.net.URL;
import java.net.URLClassLoader;

/** Test JVM only. Keep the transformer's ASM version off Minecraft's class path. */
public final class PlaytestAgent {
    private static boolean installed;

    public static void premain(String mode, Instrumentation instrumentation) throws Exception {
        if (!"hidden".equals(mode) && !"visible".equals(mode)) throw new IllegalArgumentException(mode);
        if (installed) return;
        installed = true;
        URL self = PlaytestAgent.class.getProtectionDomain().getCodeSource().getLocation();
        var loader = new URLClassLoader(new URL[]{self, new URL(self, "asm.jar")}, ClassLoader.getPlatformClassLoader());
        var transformer = loader.loadClass("minecraft.playtest.WindowTransformer").getConstructor(boolean.class)
                .newInstance("hidden".equals(mode));
        instrumentation.addTransformer((ClassFileTransformer) transformer);
    }
}
