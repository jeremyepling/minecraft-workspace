package net.minecraft.client;

import com.mojang.blaze3d.platform.Window;
import org.lwjgl.openal.AL10;
import org.lwjgl.openal.ALC10;

/** A visible client can lose focus, minimize and return with sounds already in progress. */
public class Minecraft {
    private final Window window = new Window();
    private boolean focused;
    private int frames;

    public Window getWindow() { return window; }
    public boolean isWindowActive() { return focused; }
    private void runTick(boolean tick) { if (tick) frames++; }

    private void frame(float expected) {
        int before = frames;
        runTick(true);
        if (frames != before + 1 || AL10.gain != expected) throw new AssertionError("Listener " + AL10.gain);
    }

    public static void main(String[] args) {
        var game = new Minecraft();
        game.frame(0.65F); // Device not ready
        ALC10.context = 1;
        game.frame(0F); // Launched in background
        game.frame(0F);
        game.focused = true;
        game.frame(0.65F);
        game.window.minimized = true;
        game.frame(0F);
        game.focused = false;
        game.window.minimized = false;
        game.frame(0F);
        game.focused = true;
        game.frame(0.65F);
        AL10.gain = 0F; // A muted foreground stays muted
        game.focused = false;
        game.frame(0F);
        game.focused = true;
        game.frame(0F);
    }
}
