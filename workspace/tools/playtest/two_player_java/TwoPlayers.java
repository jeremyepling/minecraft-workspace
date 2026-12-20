package workbench;

import com.mojang.authlib.GameProfile;
import io.netty.channel.embedded.EmbeddedChannel;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.network.Connection;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.PacketFlow;
import net.minecraft.network.protocol.game.ServerboundPlayerLoadedPacket;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.CommonListenerCookie;
import net.minecraft.server.network.config.PrepareSpawnTask;
import net.minecraft.server.players.NameAndId;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/** Vanilla spawn preparation loads the actual player files. Only the network peers are embedded. */
public abstract class TwoPlayers implements DedicatedServerModInitializer {
    protected String token;
    protected boolean reopen;
    protected ServerLevel level;
    protected ServerPlayer a, b;
    protected final BlockPos station;
    private NameAndId first, second;
    private PrepareSpawnTask login;
    private ServerPlayer joined;
    private int phase, ticks;
    private boolean done, exercised;

    protected TwoPlayers(int x) { station = new BlockPos(x, 64, 18); }

    protected abstract void exercise() throws IOException;
    protected abstract void verify();
    protected void beforeOwner(UUID owner) throws IOException {}

    @Override public void onInitializeServer() {
        try {
            var config = Files.readAllLines(Path.of("probe.txt"));
            token = config.get(0);
            phase = Integer.parseInt(config.get(1));
            require(phase == 1 || phase == 2, "phase");
            reopen = phase == 2;
            var owner = new NameAndId(UUID.fromString(config.get(2)), "FieldA");
            var guest = new NameAndId(UUID.fromString(config.get(3)), "FieldB");
            require(!owner.id().equals(guest.id()), "distinct profiles");
            first = reopen ? guest : owner;
            second = reopen ? owner : guest;
            ServerTickEvents.END_SERVER_TICK.register(this::tick);
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }

    private void prepare(MinecraftServer server, NameAndId profile) {
        require(server.getPlayerList().loadPlayerData(profile).isPresent() == reopen, "saved profile " + profile.name());
        login = new PrepareSpawnTask(server, profile);
        login.start(packet -> {});
    }

    private ServerPlayer connect(NameAndId profile) {
        var connection = new Connection(PacketFlow.SERVERBOUND);
        new EmbeddedChannel(connection);
        var cookie = CommonListenerCookie.createInitial(new GameProfile(profile.id(), profile.name()), false);
        var player = login.spawnPlayer(connection, cookie);
        player.connection.handleAcceptPlayerLoad(new ServerboundPlayerLoadedPacket());
        if (!reopen) {
            player.setGameMode(GameType.SURVIVAL);
            player.snapTo(Vec3.atBottomCenterOf(profile == first ? station : station.east()), 0, 0);
            require(player.getInventory().isEmpty(), "clean profile");
        }
        return player;
    }

    private void tick(MinecraftServer server) {
        if (done) return;
        try {
            require(++ticks < 1000, "spawn timeout");
            if (login == null) {
                require(server.getWorldPath(LevelResource.ROOT).toRealPath().equals(Path.of("Field Day").toRealPath()),
                        "private Field Day world");
                level = server.overworld();
                require(level.getBlockState(station.north()).is(Blocks.BARREL), "station barrel");
                prepare(server, first);
                return;
            }
            if (!exercised) {
                if (!login.tick()) return;
                if (joined == null) {
                    joined = connect(first);
                    if (reopen) beforeOwner(second.id());
                    prepare(server, second);
                    return;
                }
                var other = connect(second);
                a = reopen ? other : joined;
                b = reopen ? joined : other;
                checkPair(server);
                exercise();
                exercised = true;
                return;
            }
            checkPair(server);
            verify(); // catch delayed effects before saving
            server.getPlayerList().remove(a);
            server.getPlayerList().remove(b);
            finish("PASS " + token + " " + phase + " " + getClass().getName() + " " + first.id() + " " + second.id());
        } catch (Exception | AssertionError | LinkageError error) {
            error.printStackTrace();
            finish("FAIL " + error);
        }
    }

    private void checkPair(MinecraftServer server) {
        var players = server.getPlayerList();
        require(players.getPlayerCount() == 2 && players.getPlayer(first.id()) == joined
                && players.getPlayer(second.id()) == (reopen ? a : b), "both profiles online");
        for (var p : new ServerPlayer[]{a, b}) {
            require(p.connection.isAcceptingMessages() && p.gameMode() == GameType.SURVIVAL
                    && p.level() == level && p.blockPosition().closerThan(station, 4), "live Survival player at station");
        }
    }

    protected ItemStack named(ItemStack stack, String label) {
        stack.set(DataComponents.CUSTOM_NAME, Component.literal(token + "-" + label));
        return stack;
    }

    protected void inventory(ServerPlayer player, int slot, ItemStack expected) {
        var inv = player.getInventory();
        for (int i = 0; i < inv.getContainerSize(); i++) {
            require(ItemStack.matches(inv.getItem(i), i == slot ? expected : ItemStack.EMPTY),
                    player.getPlainTextName() + " inventory slot " + i);
        }
        require(level.getEntitiesOfClass(ItemEntity.class, new AABB(station).inflate(6),
                entity -> entity.isAlive() && entity.getItem().has(DataComponents.CUSTOM_NAME)).isEmpty(), "named drop");
    }

    protected static void require(boolean ok, String label) {
        if (!ok) throw new AssertionError(label);
    }

    private void finish(String result) {
        done = true;
        try {
            System.out.println("Workbench " + result);
            var tmp = Files.writeString(Path.of("probe.tmp"), result);
            Files.move(tmp, Path.of("phase-" + phase + ".result"));
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }
}
