package local.profileprobe;

import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.minecraft.client.Minecraft;

@Mod("profileprobe")
public final class Neo {
    public Neo() {
        NeoForge.EVENT_BUS.addListener((ClientTickEvent.Post e) -> ProfileProbe.tick(Minecraft.getInstance()));
    }
}
