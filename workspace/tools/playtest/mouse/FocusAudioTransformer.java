package minecraft.playtest;

import java.lang.instrument.ClassFileTransformer;
import java.security.ProtectionDomain;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;

import static org.objectweb.asm.Opcodes.*;

/** Visible test clients only. Silence even looping OpenAL sources when the window loses focus. */
public final class FocusAudioTransformer implements ClassFileTransformer {
    private static final String GAIN = "workbench$savedListenerGain";
    private static final int AL_GAIN = 0x100A;
    private static final String AL = "org/lwjgl/openal/AL10";
    private static final String WINDOW = "com/mojang/blaze3d/platform/Window";
    private final java.io.PrintStream launchLog = System.err;

    @Override public byte[] transform(ClassLoader loader, String name, Class<?> type, ProtectionDomain domain, byte[] bytes) {
        String owner = name == null ? new ClassReader(bytes).getClassName() : name;
        String tick, active;
        switch (owner) {
            case "net/minecraft/client/Minecraft" -> { tick = "runTick"; active = "isWindowActive"; }
            case "net/minecraft/class_310" -> { tick = "method_1523"; active = "method_1569"; }
            case "fgo" -> { tick = "c"; active = "aA"; } // 1.21.1 official
            default -> { return null; }
        }

        // Older GLFW clients signal minimization through focus loss alone.
        boolean iconified = active.equals("isWindowActive") && hasIconified(loader);
        var reader = new ClassReader(bytes);
        var writer = new ClassWriter(reader, ClassWriter.COMPUTE_MAXS);
        var visitor = new ClassVisitor(ASM9, writer) {
            boolean foundTick, foundActive;

            @Override public void visitEnd() {
                super.visitField(ACC_PRIVATE | ACC_SYNTHETIC, GAIN, "F", null, null).visitEnd();
                super.visitEnd();
            }

            @Override public MethodVisitor visitMethod(int access, String method, String desc,
                                                       String signature, String[] exceptions) {
                var out = super.visitMethod(access, method, desc, signature, exceptions);
                if (method.equals(active) && desc.equals("()Z")) foundActive = true;
                if (!method.equals(tick) || !desc.equals("(Z)V") || (access & ACC_STATIC) != 0) return out;
                foundTick = true;
                return new MethodVisitor(ASM9, out) {
                    @Override public void visitCode() {
                        super.visitCode();
                        syncListener(mv, owner, active, iconified);
                    }
                };
            }
        };
        reader.accept(visitor, 0);
        if (!visitor.foundActive || !visitor.foundTick) return null;
        launchLog.println("Minecraft playtest: background audio guard active");
        return writer.toByteArray();
    }

    private static boolean hasIconified(ClassLoader loader) {
        try (var stream = loader.getResourceAsStream(WINDOW + ".class")) {
            if (stream == null) return false;
            var check = new ClassVisitor(ASM9) {
                boolean found;
                @Override public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                    if (name.equals("isIconified") && desc.equals("()Z")) found = true;
                    return null;
                }
            };
            new ClassReader(stream).accept(check, ClassReader.SKIP_CODE);
            return check.found;
        } catch (java.io.IOException ignored) {
            return false;
        }
    }

    private static void syncListener(MethodVisitor out, String owner, String active, boolean iconified) {
        var mute = new Label();
        var done = new Label();
        // Run on the game's main thread. No audio device or context is also a valid test.
        out.visitMethodInsn(INVOKESTATIC, "org/lwjgl/openal/ALC10", "alcGetCurrentContext", "()J", false);
        out.visitInsn(LCONST_0);
        out.visitInsn(LCMP);
        out.visitJumpInsn(IFEQ, done);
        out.visitVarInsn(ALOAD, 0);
        out.visitMethodInsn(INVOKEVIRTUAL, owner, active, "()Z", false);
        out.visitJumpInsn(IFEQ, mute);
        if (iconified) {
            out.visitVarInsn(ALOAD, 0);
            out.visitMethodInsn(INVOKEVIRTUAL, owner, "getWindow", "()L" + WINDOW + ";", false);
            out.visitMethodInsn(INVOKEVIRTUAL, WINDOW, "isIconified", "()Z", false);
            out.visitJumpInsn(IFNE, mute);
        }

        // Only restore a gain this guard actually changed.
        out.visitVarInsn(ALOAD, 0);
        out.visitFieldInsn(GETFIELD, owner, GAIN, "F");
        out.visitInsn(FCONST_0);
        out.visitInsn(FCMPL);
        out.visitJumpInsn(IFLE, done);
        out.visitLdcInsn(AL_GAIN);
        out.visitVarInsn(ALOAD, 0);
        out.visitFieldInsn(GETFIELD, owner, GAIN, "F");
        out.visitMethodInsn(INVOKESTATIC, AL, "alListenerf", "(IF)V", false);
        out.visitVarInsn(ALOAD, 0);
        out.visitInsn(FCONST_0);
        out.visitFieldInsn(PUTFIELD, owner, GAIN, "F");
        out.visitJumpInsn(GOTO, done);

        out.visitLabel(mute);
        out.visitFrame(F_SAME, 0, null, 0, null);
        out.visitLdcInsn(AL_GAIN);
        out.visitMethodInsn(INVOKESTATIC, AL, "alGetListenerf", "(I)F", false);
        out.visitInsn(FCONST_0);
        out.visitInsn(FCMPL);
        out.visitJumpInsn(IFLE, done);
        out.visitVarInsn(ALOAD, 0);
        out.visitLdcInsn(AL_GAIN);
        out.visitMethodInsn(INVOKESTATIC, AL, "alGetListenerf", "(I)F", false);
        out.visitFieldInsn(PUTFIELD, owner, GAIN, "F");
        out.visitLdcInsn(AL_GAIN);
        out.visitInsn(FCONST_0);
        out.visitMethodInsn(INVOKESTATIC, AL, "alListenerf", "(IF)V", false);
        out.visitLabel(done);
        out.visitFrame(F_SAME, 0, null, 0, null);
    }
}
