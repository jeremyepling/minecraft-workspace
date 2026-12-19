import static org.lwjgl.sdl.SDLVideo.*;
import static org.lwjgl.sdl.SDLMouse.*;

/** Verify the SDL3 boundary without initializing native code. */
public class VerifySdl {
    public static void main(String[] args) {
        boolean hidden = args[0].equals("hidden");
        for (long renderer : new long[]{2L, 268435456L}) {
            long flags = SDL_CreateWindow("test", 100, 100, renderer | 1 | 256 | 1048576);
            if (flags != (renderer | 0x80000000L | (hidden ? 8 : 0))) throw new AssertionError("creation flags");
        }
        if (SDL_ShowWindow(1) != hidden || SDL_RestoreWindow(1) != hidden) throw new AssertionError("visibility");
        if (!SDL_RaiseWindow(1) || !SDL_SetWindowFullscreen(1,true) || !SDL_SetWindowMouseGrab(1,true)
                || !SDL_SetWindowKeyboardGrab(1,true) || !SDL_SetWindowRelativeMouseMode(1,true)
                || !SDL_CaptureMouse(true) || !SDL_WarpMouseGlobal(5,6)) throw new AssertionError("native call");
        SDL_WarpMouseInWindow(1,5,6);
        System.out.println("PASS SDL " + args[0]);
    }
}
