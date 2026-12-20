package net.j40climb.mallet;

import java.util.List;
import net.j40climb.mallet.brush.BrushSettings;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import workbench.Exchange;

// BrushMemory is the package-private implementation of Save Mix and Reset.
public final class Workshop extends Exchange {
    public Workshop() { super(0); }

    private BrushSettings preset(boolean originalA) {
        return new BrushSettings("paint", "patches", List.of(originalA ? "minecraft:blue_wool" : "minecraft:red_wool"),
                false, originalA ? 65 : 40, 5, 6, originalA ? 218L : -401L, 0, 7, false, "", "", "",
                BrushSettings.Shape.FULL, BrushSettings.Tuning.DEFAULT, false);
    }

    @Override protected ItemStack tool(boolean originalA, boolean changed) {
        var brush = BuiltInRegistries.ITEM.getValue(Identifier.parse("builders_workshop:paintbrush"));
        var stack = named(new ItemStack(brush), originalA ? "A" : "B");
        if (!changed) BrushMemory.save(stack, preset(originalA));
        return stack;
    }

    @Override protected void readSettings(boolean changed) {
        var actual = BrushMemory.read(a.getMainHandItem());
        require(changed ? actual == null : preset(false).equals(actual), "A's acquired preset");
        require(preset(true).equals(BrushMemory.read(b.getMainHandItem())), "B's acquired preset");
    }

    @Override protected void changeRestoredTool() {
        BrushMemory.reset(a.getMainHandItem(), "paint");
    }
}
