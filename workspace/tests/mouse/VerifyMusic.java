import net.minecraft.client.Options;
import net.minecraft.sounds.SoundSource;

public class VerifyMusic {
    public static void main(String[] args) {
        boolean muted = args[0].equals("muted");
        var options = new Options();
        float music = muted ? 0F : 0.75F;
        expect(options.getSoundSourceVolume(SoundSource.MUSIC), music);
        expect(options.getFinalSoundSourceVolume(SoundSource.MUSIC), music * 0.8F);
        expect(options.getFinalSoundSourceVolume(SoundSource.BLOCKS), 0.75F * 0.8F);
        expect(options.getFinalSoundSourceVolume(SoundSource.RECORDS), 0.5F * 0.8F);
        expect(options.getSoundSourceVolume(Options.Sound.MUSIC), 0.25F);
        expect(new fgs().a(avq.MUSIC), music);
        expect(new fgs().a(avq.BLOCKS), 0.75F);
    }

    private static void expect(float actual, float expected) {
        if (actual != expected) throw new AssertionError("Expected " + expected + ", got " + actual);
    }
}
