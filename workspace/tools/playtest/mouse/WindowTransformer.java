package minecraft.playtest;

import java.lang.instrument.ClassFileTransformer;
import java.security.ProtectionDomain;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import static org.objectweb.asm.Opcodes.*;

/** Keep GLFW's native cursor and focus operations away from the Windows desktop.
 * Rendering and Minecraft's logical input state remain available to fixtures.
 */
public final class WindowTransformer implements ClassFileTransformer {
    private static final String GLFW = "org/lwjgl/glfw/GLFW";
    private static final int FOCUSED = 0x20001, VISIBLE = 0x20004, CENTER_CURSOR = 0x20009, FOCUS_ON_SHOW = 0x2000C;
    private static final int CURSOR = 0x33001, RAW_MOUSE_MOTION = 0x33005;
    private final boolean hidden;

    public WindowTransformer(boolean hidden) {
        this.hidden = hidden;
    }

    @Override public byte[] transform(ClassLoader loader, String name, Class<?> type, ProtectionDomain domain, byte[] bytes) {
        if (!GLFW.equals(name)) return null;
        // A transformer exception alone would let the JVM load the original desktop-grabbing class.
        try {
            var required = new HashSet<>(Set.of("nglfwCreateWindow(IIJJJ)J", "glfwShowWindow(J)V",
                    "glfwFocusWindow(J)V", "glfwSetInputMode(JII)V", "glfwSetCursorPos(JDD)V",
                    "glfwSetWindowMonitor(JJIIIII)V"));
            var reader = new ClassReader(bytes);
            var writer = new ClassWriter(reader, ClassWriter.COMPUTE_MAXS);
            reader.accept(new ClassVisitor(ASM9, writer) {
                @Override public MethodVisitor visitMethod(int access, String method, String desc,
                                                           String signature, String[] exceptions) {
                    var out = super.visitMethod(access, method, desc, signature, exceptions);
                    if ((access & ACC_STATIC) == 0 || (access & ACC_NATIVE) != 0) return out;
                    required.remove(method + desc);
                    boolean suppress = switch (method) {
                        case "glfwSetCursorPos", "glfwFocusWindow", "glfwRequestWindowAttention",
                                "glfwSetWindowMonitor" -> true;
                        case "glfwShowWindow", "glfwRestoreWindow", "glfwMaximizeWindow" -> hidden;
                        default -> false;
                    };
                    if (suppress && desc.endsWith(")V")) {
                        out.visitCode();
                        out.visitInsn(RETURN);
                        out.visitMaxs(0, 0);
                        out.visitEnd();
                        return null;
                    }
                    if (!method.equals("nglfwCreateWindow") && !method.equals("glfwSetInputMode")) return out;
                    return new MethodVisitor(ASM9, out) {
                        @Override public void visitCode() {
                            super.visitCode();
                            if (method.equals("nglfwCreateWindow")) {
                                // Set hints after Minecraft resets the defaults. Force windowed mode.
                                visitInsn(LCONST_0);
                                visitVarInsn(LSTORE, 4);
                                for (int hint : new int[]{FOCUSED, CENTER_CURSOR, FOCUS_ON_SHOW, VISIBLE}) {
                                    if (hint == VISIBLE && !hidden) continue;
                                    visitLdcInsn(hint);
                                    visitInsn(ICONST_0);
                                    visitMethodInsn(INVOKESTATIC, GLFW, "glfwWindowHint", "(II)V", false);
                                }
                            } else {
                                for (int mode : new int[]{CURSOR, RAW_MOUSE_MOTION}) {
                                    var next = new Label();
                                    visitVarInsn(ILOAD, 2);
                                    visitLdcInsn(mode);
                                    visitJumpInsn(IF_ICMPNE, next);
                                    visitInsn(RETURN);
                                    visitLabel(next);
                                    visitFrame(F_SAME, 0, null, 0, null);
                                }
                            }
                        }
                    };
                }
            }, 0);
            if (!required.isEmpty()) throw new IllegalStateException("Unsupported GLFW methods " + required);
            System.err.println("Minecraft playtest: mouse capture blocked, window " + (hidden ? "hidden" : "visible"));
            return writer.toByteArray();
        } catch (Throwable failure) {
            failure.printStackTrace();
            return new byte[1]; // fail class definition, never fall back to native mouse capture
        }
    }
}
