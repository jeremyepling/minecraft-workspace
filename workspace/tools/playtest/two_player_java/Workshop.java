package net.j40climb.mallet;

import java.util.List;
import net.j40climb.mallet.brush.BrushSettings;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import workbench.Exchange;

// Use the same item operations as Save and Delete in the Paintbrush palette list.
public final class Workshop extends Exchange {
    public Workshop() { super(0); }

    private BrushSettings preset(boolean originalA) {
        return BrushSettings.defaults("paint", List.of(originalA ? "minecraft:blue_wool" : "minecraft:red_wool"),
                originalA ? 218L : -401L);
    }

    @Override protected ItemStack tool(boolean originalA, boolean changed) {
        var brush = BuiltInRegistries.ITEM.getValue(Identifier.parse("block_and_brush:paintbrush"));
        var stack = named(new ItemStack(brush), originalA ? "A" : "B");
        if (!changed) require(BrushMemory.save(stack, preset(originalA)), "save Paintbrush preset");
        return stack;
    }

    @Override protected void readSettings(boolean changed) {
        var acquiredByA = a.getMainHandItem();
        var acquiredByB = b.getMainHandItem();
        var red = preset(false);
        var blue = preset(true);
        require(changed ? BrushMemory.read(acquiredByA) == null : red.equals(BrushMemory.read(acquiredByA)),
                "A's acquired preset");
        require(BrushMemory.mixes(acquiredByA).equals(changed ? List.of() : List.of(red)), "A's saved palettes");
        require(blue.equals(BrushMemory.read(acquiredByB)), "B's acquired preset");
        require(BrushMemory.mixes(acquiredByB).equals(List.of(blue)), "B's saved palettes");
    }

    @Override protected void changeRestoredTool() {
        require(BrushMemory.deleteMix(a.getMainHandItem(), preset(false)), "delete A's restored red preset");
    }
}
