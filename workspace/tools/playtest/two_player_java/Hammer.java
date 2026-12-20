package workbench;

import net.j40climb.hammer.common.item.abilities.data.MiningModeData;
import net.j40climb.hammer.common.item.abilities.data.MiningShape;
import net.j40climb.hammer.common.item.abilities.networking.CycleMiningModePayload;
import net.j40climb.hammer.common.item.hammer.HammerItem;
import net.j40climb.hammer.setup.HammerRegistry;
import net.minecraft.world.item.ItemStack;

public final class Hammer extends Exchange {
    public Hammer() { super(-8); }

    private MiningModeData mode(boolean originalA, boolean changed) {
        if (originalA) return new MiningModeData(MiningShape.FLAT_5X5, 2, 25, false, 4);
        // B's favorites are 3x3 and Single, so one cycle wraps back to Single.
        return new MiningModeData(changed ? MiningShape.SINGLE : MiningShape.FLAT_3X3, changed ? 0 : 1, 9, false, 3);
    }

    @Override protected ItemStack tool(boolean originalA, boolean changed) {
        var stack = named(new ItemStack(HammerRegistry.RESONANT_HAMMER.get()), originalA ? "A" : "B");
        stack.set(HammerRegistry.HAMMER_CHARGE.get(), originalA ? 17 : 32);
        stack.set(HammerRegistry.MULTI_BLOCK_MINING.get(), mode(originalA, changed));
        return stack;
    }

    @Override protected void readSettings(boolean changed) {
        require(MiningModeData.effective(a.getMainHandItem()).equals(mode(false, changed))
                && HammerItem.charge(a.getMainHandItem()) == 32, "A's acquired Hammer");
        require(MiningModeData.effective(b.getMainHandItem()).equals(mode(true, false))
                && HammerItem.charge(b.getMainHandItem()) == 17, "B's acquired Hammer");
    }

    @Override protected void changeRestoredTool() {
        CycleMiningModePayload.onServerReceived(CycleMiningModePayload.INSTANCE, a);
    }
}
