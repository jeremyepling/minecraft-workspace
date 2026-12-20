package workbench;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;
import net.j40climb.florafauna.common.block.husk.HuskBlockEntity;
import net.j40climb.florafauna.common.block.husk.HuskDeathHandler;
import net.j40climb.florafauna.common.block.husk.HuskRecoveryService;
import net.j40climb.florafauna.common.symbiote.data.PlayerSymbioteData;
import net.j40climb.florafauna.common.symbiote.data.SymbioteState;
import net.j40climb.florafauna.platform.AttachmentAccess;
import net.j40climb.florafauna.setup.FloraFaunaRegistry;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;

public final class Flora extends TwoPlayers {
    private static final Path DEATH = Path.of("death-id");
    private UUID death;

    public Flora() { super(8); }

    private ItemStack copper() { return named(new ItemStack(Items.COPPER_INGOT, 17), "A"); }
    private ItemStack guest() { return named(new ItemStack(Items.GOLD_INGOT, 3), "B"); }

    private void marker(UUID owner, boolean claimed) {
        require(level.getBlockEntity(station) instanceof HuskBlockEntity husk
                && owner.equals(husk.getOwnerUUID()) && death.equals(husk.getDeathId())
                && husk.isEmpty() == claimed, "original Husk marker and owner");
    }

    @Override protected void beforeOwner(UUID owner) throws IOException {
        // The owner's tick can repair a missing marker. Inspect before they connect.
        death = UUID.fromString(Files.readString(DEATH));
        marker(owner, false);
    }

    private InteractionResult use(ServerPlayer player) {
        var hit = new BlockHitResult(Vec3.atBottomCenterOf(station.above()), Direction.UP, station, false);
        return level.getBlockState(station).useItemOn(player.getMainHandItem(), level, player, InteractionHand.MAIN_HAND, hit);
    }

    private void checkClaim(boolean claimed) {
        marker(a.getUUID(), claimed);
        inventory(a, 7, claimed ? copper() : ItemStack.EMPTY);
        inventory(b, 8, guest());
        for (int i = 0; i < HuskBlockEntity.TOTAL_SLOTS; i++) {
            require(ItemStack.matches(HuskRecoveryService.storedItem(a, death, i),
                    !claimed && i == 7 ? copper() : ItemStack.EMPTY), "owner recovery slot " + i);
            require(HuskRecoveryService.storedItem(b, death, i).isEmpty(), "stranger recovery slot " + i);
        }
        var state = AttachmentAccess.get(a, FloraFaunaRegistry.PLAYER_SYMBIOTE_DATA).symbioteState();
        require(state == (claimed ? SymbioteState.BONDED_ACTIVE : SymbioteState.BONDED_WEAKENED), "owner bond");
    }

    @Override protected void exercise() throws IOException {
        if (!reopen) {
            require(level.isEmptyBlock(station), "empty plot");
            AttachmentAccess.set(a, FloraFaunaRegistry.PLAYER_SYMBIOTE_DATA,
                    PlayerSymbioteData.DEFAULT.withSymbioteState(SymbioteState.BONDED_ACTIVE));
            a.getInventory().setItem(7, copper());
            b.getInventory().setItem(8, guest());
            HuskDeathHandler.onPlayerDeath(a);
            require(level.getBlockEntity(station) instanceof HuskBlockEntity, "Husk captured on death");
            death = ((HuskBlockEntity)level.getBlockEntity(station)).getDeathId();
            Files.writeString(DEATH, death.toString());
            a.snapTo(Vec3.atBottomCenterOf(station.west()), 0, 0);
        }
        checkClaim(false);
        require(use(b) == InteractionResult.FAIL, "stranger refused");
        checkClaim(false);
        if (reopen) {
            require(use(a).consumesAction(), "owner recovery");
            checkClaim(true);
            use(a);
            checkClaim(true);
        }
    }

    @Override protected void verify() { checkClaim(reopen); }
}
