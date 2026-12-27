package net.minecraft.client;

public class Options {
    public enum Sound { MUSIC, BLOCKS, RECORDS }

    public float getSoundSourceVolume(net.minecraft.sounds.SoundSource source) {
        return switch (source) {
            case MASTER -> 1F;
            case RECORDS -> 0.5F;
            default -> 0.75F;
        };
    }

    public float getFinalSoundSourceVolume(net.minecraft.sounds.SoundSource source) {
        return getSoundSourceVolume(source) * 0.8F;
    }

    public float getSoundSourceVolume(Sound source) {
        return 0.25F;
    }
}
