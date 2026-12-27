package org.lwjgl.openal;

public final class AL10 {
    public static float gain = 0.65F;
    public static float alGetListenerf(int key) {
        if (key != 0x100A || ALC10.context == 0) throw new AssertionError();
        return gain;
    }
    public static void alListenerf(int key, float value) {
        alGetListenerf(key);
        gain = value;
    }
}
