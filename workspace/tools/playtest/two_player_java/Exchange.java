package workbench;

import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.ItemStack;

/** Each player drops their own tool and picks up the other player's stack. */
public abstract class Exchange extends TwoPlayers {
    protected Exchange(int x) { super(x); }

    protected abstract ItemStack tool(boolean originalA, boolean changed);
    protected abstract void changeRestoredTool();
    protected abstract void readSettings(boolean changed);

    private ItemEntity drop(ServerPlayer from, ServerPlayer to) {
        var entity = new ItemEntity(level, to.getX(), to.getY(), to.getZ(), from.getInventory().removeItemNoUpdate(0));
        entity.setNoPickUpDelay();
        require(level.addFreshEntity(entity), "drop");
        return entity;
    }

    @Override protected void exercise() {
        if (!reopen) {
            a.getInventory().setItem(0, tool(true, false));
            b.getInventory().setItem(0, tool(false, false));
            var fromA = drop(a, b);
            var fromB = drop(b, a);
            fromA.playerTouch(b);
            fromB.playerTouch(a);
            require(!fromA.isAlive() && !fromB.isAlive(), "both pickups");
        }
        checkTools(false);
        if (reopen) {
            changeRestoredTool();
            checkTools(true);
        }
    }

    private void checkTools(boolean changed) {
        inventory(a, 0, tool(false, changed));
        inventory(b, 0, tool(true, false));
        readSettings(changed);
    }

    @Override protected void verify() { checkTools(reopen); }
}
