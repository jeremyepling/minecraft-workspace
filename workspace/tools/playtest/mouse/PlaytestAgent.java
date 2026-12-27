package minecraft.playtest;

import java.lang.instrument.ClassFileTransformer;
import java.lang.instrument.Instrumentation;
import java.net.URL;
import java.net.URLClassLoader;

/** Test JVM only. Keep the transformer's ASM version off Minecraft's class path. */
public final class PlaytestAgent {
    private static boolean installed;

    public static void premain(String mode, Instrumentation instrumentation) throws Exception {
        // A direct game command may supply an absolute java path, bypassing PATH.
        // Check before initializing the input guard, including dedicated servers.
        if (mode != null && mode.startsWith("runtime-")) {
            int required = Integer.parseInt(mode.substring("runtime-".length()));
            if (Runtime.version().feature() != required) {
                System.err.println("Workbench expected Java " + required + ", got " + Runtime.version());
                System.exit(2);
            }
            return;
        }
        if (!"hidden".equals(mode) && !"visible".equals(mode) && !"capture".equals(mode)) {
            throw new IllegalArgumentException(mode);
        }
        if (installed) return;
        installed = true;
        boolean hidden = "hidden".equals(mode);
        URL self = PlaytestAgent.class.getProtectionDomain().getCodeSource().getLocation();
        var loader = new URLClassLoader(new URL[]{self, new URL(self, "asm.jar")}, ClassLoader.getPlatformClassLoader());
        instrumentation.addTransformer((ClassFileTransformer) loader.loadClass("minecraft.playtest.MusicTransformer")
                .getConstructor(boolean.class).newInstance(hidden));
        if (!hidden) {
            instrumentation.addTransformer((ClassFileTransformer) loader.loadClass("minecraft.playtest.FocusAudioTransformer")
                    .getConstructor().newInstance());
        }
        if (!"capture".equals(mode)) {
            var transformer = loader.loadClass("minecraft.playtest.WindowTransformer").getConstructor(boolean.class)
                    .newInstance(hidden);
            instrumentation.addTransformer((ClassFileTransformer) transformer);
        }
    }
}
