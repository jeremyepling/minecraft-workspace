package minecraft.playtest;

import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.MethodVisitor;
import static org.objectweb.asm.Opcodes.*;

/** Minecraft 26.3+ creates both OpenGL and Vulkan windows through LWJGL SDL3. */
final class SdlTransformer {
    static final String VIDEO = "org/lwjgl/sdl/SDLVideo", MOUSE = "org/lwjgl/sdl/SDLMouse";
    private static final long HIDDEN = 8L, NOT_FOCUSABLE = 0x80000000L;
    private static final long FULLSCREEN = 1, MAXIMIZED = 128, MOUSE_GRABBED = 256, INPUT_FOCUS = 512,
            MOUSE_FOCUS = 1024, MOUSE_CAPTURE = 16384, ALWAYS_ON_TOP = 65536, KEYBOARD_GRABBED = 1048576;
    private static final long UNWANTED = FULLSCREEN | MAXIMIZED | MOUSE_GRABBED | INPUT_FOCUS
            | MOUSE_FOCUS | MOUSE_CAPTURE | ALWAYS_ON_TOP | KEYBOARD_GRABBED;

    static byte[] rewrite(String name, byte[] bytes, boolean hidden) {
        boolean video = VIDEO.equals(name);
        var required = new HashSet<>(video
                ? Set.of("SDL_CreateWindow(Ljava/lang/CharSequence;IIJ)J", "SDL_ShowWindow(J)Z",
                        "SDL_RaiseWindow(J)Z", "SDL_SetWindowFullscreen(JZ)Z", "SDL_SetWindowMouseGrab(JZ)Z",
                        "SDL_SetWindowKeyboardGrab(JZ)Z")
                : Set.of("SDL_SetWindowRelativeMouseMode(JZ)Z", "SDL_WarpMouseInWindow(JFF)V",
                        "SDL_WarpMouseGlobal(FF)Z", "SDL_CaptureMouse(Z)Z"));
        var reader = new ClassReader(bytes);
        var writer = new ClassWriter(reader, ClassWriter.COMPUTE_MAXS);
        reader.accept(new ClassVisitor(ASM9, writer) {
            @Override public MethodVisitor visitMethod(int access, String method, String desc,
                                                       String signature, String[] exceptions) {
                var out = super.visitMethod(access, method, desc, signature, exceptions);
                if ((access & ACC_STATIC) == 0 || (access & ACC_NATIVE) != 0) return out;
                required.remove(method + desc);
                if (video && method.equals("SDL_CreateWindow") && desc.endsWith(";IIJ)J")) {
                    return new MethodVisitor(ASM9, out) {
                        @Override public void visitCode() {
                            super.visitCode();
                            visitVarInsn(LLOAD, 3);
                            visitLdcInsn(~UNWANTED);
                            visitInsn(LAND);
                            visitLdcInsn(NOT_FOCUSABLE | (hidden ? HIDDEN : 0L));
                            visitInsn(LOR);
                            visitVarInsn(LSTORE, 3);
                        }
                    };
                }
                boolean suppress = switch (method) {
                    case "SDL_ShowWindow", "SDL_RestoreWindow", "SDL_MaximizeWindow" -> hidden;
                    case "SDL_RaiseWindow", "SDL_SetWindowFullscreen", "SDL_SetWindowMouseGrab",
                            "SDL_SetWindowKeyboardGrab", "SDL_SetWindowFocusable", "SDL_SetWindowAlwaysOnTop",
                            "SDL_SetWindowMouseRect", "SDL_SetWindowRelativeMouseMode", "SDL_CaptureMouse",
                            "SDL_WarpMouseInWindow", "SDL_WarpMouseGlobal" -> true;
                    default -> false;
                };
                if (!suppress) return out;
                out.visitCode();
                if (desc.endsWith(")Z")) {
                    out.visitInsn(ICONST_1);
                    out.visitInsn(IRETURN);
                } else if (desc.endsWith(")V")) out.visitInsn(RETURN);
                else throw new IllegalStateException("Unknown SDL signature " + method + desc);
                out.visitMaxs(0, 0);
                out.visitEnd();
                return null;
            }
        }, 0);
        if (!required.isEmpty()) throw new IllegalStateException("Unsupported SDL methods " + required);
        return writer.toByteArray();
    }
}
