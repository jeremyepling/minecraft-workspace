package minecraft.playtest;

import java.lang.instrument.ClassFileTransformer;
import java.security.ProtectionDomain;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import static org.objectweb.asm.Opcodes.*;

/** Override the playback volume for the MUSIC category in this test JVM only. */
public final class MusicTransformer implements ClassFileTransformer {
    private final java.io.PrintStream launchLog = System.err;

    @Override public byte[] transform(ClassLoader loader, String name, Class<?> type, ProtectionDomain domain, byte[] bytes) {
        if (name == null) name = new ClassReader(bytes).getClassName();
        var target = switch (name) {
            case "net/minecraft/client/Options" -> new Target("net/minecraft/sounds/SoundSource",
                    Set.of("getSoundSourceVolume", "getFinalSoundSourceVolume", "m_92147_"));
            case "net/minecraft/class_315" -> new Target("net/minecraft/class_3419",
                    Set.of("method_1630", "method_71978"));
            case "fgs" -> new Target("avq", Set.of("a")); // Mojang 1.21.x through 1.21.1
            case "gfo" -> new Target("bdb", Set.of("a", "b")); // Mojang 1.21.11
            case "enr" -> new Target("ami", Set.of("a")); // Mojang 1.20.1
            default -> null;
        };
        if (target == null) return null;

        var reader = new ClassReader(bytes);
        var writer = new ClassWriter(reader, ClassWriter.COMPUTE_MAXS);
        var visitor = new ClassVisitor(ASM9, writer) {
            private int matches;

            @Override public MethodVisitor visitMethod(int access, String method, String desc,
                                                       String signature, String[] exceptions) {
                var out = super.visitMethod(access, method, desc, signature, exceptions);
                if (!target.methods.contains(method) || !desc.equals("(L" + target.soundSource + ";)F")
                        || (access & (ACC_STATIC | ACC_NATIVE | ACC_ABSTRACT)) != 0) return out;
                matches++;
                return new MethodVisitor(ASM9, out) {
                    @Override public void visitCode() {
                        super.visitCode();
                        // Enum names remain stable when the class and fields are remapped.
                        var original = new Label();
                        visitVarInsn(ALOAD, 1);
                        visitMethodInsn(INVOKEVIRTUAL, "java/lang/Enum", "name", "()Ljava/lang/String;", false);
                        visitLdcInsn("MUSIC");
                        visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false);
                        visitJumpInsn(IFEQ, original);
                        visitInsn(FCONST_0);
                        visitInsn(FRETURN);
                        visitLabel(original);
                        visitFrame(F_SAME, 0, null, 0, null);
                    }
                };
            }

            byte[] result() {
                if (matches == 0) return null;
                launchLog.println("Minecraft playtest: music muted");
                return writer.toByteArray();
            }
        };
        reader.accept(visitor, 0);
        return visitor.result();
    }

    private record Target(String soundSource, Set<String> methods) {}
}
