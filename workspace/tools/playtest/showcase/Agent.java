package minecraft.showcase;

import java.lang.instrument.Instrumentation;

/** Gradle also starts its wrapper and toolchain probes with JAVA_TOOL_OPTIONS. */
public final class Agent {
    public static void premain(String directory, Instrumentation instrumentation) throws Exception {
        if (Runtime.version().feature() >= 25 && "hidden".equals(System.getenv("MINECRAFT_PLAYTEST_INPUT"))) {
            Class.forName("minecraft.showcase.Recorder").getMethod("premain", String.class, Instrumentation.class)
                    .invoke(null, directory, instrumentation);
        }
    }
}
