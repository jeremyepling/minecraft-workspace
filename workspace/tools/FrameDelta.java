import java.awt.image.BufferedImage;
import java.io.File;
import javax.imageio.ImageIO;

/** Compare unscaled framebuffer pixels without launching a display or writing an image. */
class FrameDelta {
    public static void main(String[] args) throws Exception {
        BufferedImage a = ImageIO.read(new File(args[0]));
        BufferedImage b = ImageIO.read(new File(args[1]));
        int x = Integer.parseInt(args[2]), y = Integer.parseInt(args[3]);
        int w = Integer.parseInt(args[4]), h = Integer.parseInt(args[5]), tolerance = Integer.parseInt(args[6]);
        if (a == null || b == null || a.getWidth() != b.getWidth() || a.getHeight() != b.getHeight()
                || x < 0 || y < 0 || w < 1 || h < 1 || w > a.getWidth() - x || h > a.getHeight() - y) {
            throw new IllegalArgumentException("Unmatched frames or invalid region");
        }
        int count = 0, max = 0;
        long sum = 0;
        for (int j = y; j < y+h; j++) {
            for (int i = x; i < x+w; i++) {
                int left = a.getRGB(i, j), right = b.getRGB(i, j), delta = 0;
                for (int shift = 0; shift <= 24; shift += 8) {
                    delta = Math.max(delta, Math.abs(((left >>> shift) & 255) - ((right >>> shift) & 255)));
                }
                max = Math.max(max, delta);
                sum += delta;
                if (delta > tolerance) count++;
            }
        }
        System.out.println(count + " " + max + " " + sum);
    }
}
