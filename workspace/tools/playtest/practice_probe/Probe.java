package workbenchprobe;

import com.mojang.authlib.GameProfile;
import io.netty.channel.embedded.EmbeddedChannel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.Connection;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.PacketFlow;
import net.minecraft.network.protocol.game.ServerboundAcceptTeleportationPacket;
import net.minecraft.network.protocol.game.ServerboundUseItemOnPacket;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ClientInformation;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.CommonListenerCookie;
import net.minecraft.world.Container;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.animal.Cow;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.SignBlockEntity;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.tick.ServerTickEvent;
import net.neoforged.neoforge.network.registration.NetworkRegistry;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Properties;
import java.util.UUID;

/** Installed only in a fresh loopback server, never in a player's profile. */
@Mod("practice_probe")
public class Probe {
    private enum Phase { START, FRESH, RETURN, MOVED, CARGO, NAMED, LATE_CELL, OCCUPIED, WALL, RESTORED, REPEAT,
                         EMPTY_LOGIN, EMPTY, NEXT, AGAIN, DONE }
    private final Properties config = new Properties();
    private final UUID uuid = UUID.fromString("756b9dda-6c9e-4db5-82a1-9a05714b59dd");
    private final List<ItemStack> original = new ArrayList<>(), neighbor = new ArrayList<>();
    private final List<ItemStack> carried = new ArrayList<>(), guarded = new ArrayList<>();
    private int ticks, station, sequence;
    private Phase phase = Phase.START;
    private ServerPlayer player;
    private Vec3 savedPosition;
    private long pressedAt;
    private Cow witness;

    public Probe() {
        try (var in = Files.newInputStream(Path.of("probe.properties"))) {
            config.load(in);
            NeoForge.EVENT_BUS.addListener(this::tick);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    private static void require(boolean ok, String msg) {
        if (!ok) throw new IllegalStateException(msg);
    }

    private BlockPos pos(int index) {
        String[] p = config.getProperty("origin" + index).split(",");
        return new BlockPos(Integer.parseInt(p[0]), Integer.parseInt(p[1]), Integer.parseInt(p[2]));
    }

    private int count() {
        return Integer.parseInt(config.getProperty("stations"));
    }

    private Container barrel(MinecraftServer server, int index) {
        var p = pos(index).offset(-4, 0, 0);
        var level = server.overworld();
        require(level.isLoaded(p) && level.getBlockState(p).is(Blocks.BARREL), "missing barrel " + p);
        var b = level.getBlockEntity(p);
        require(b instanceof Container, "missing container " + p);
        return (Container)b;
    }

    private static void snapshot(Container c, List<ItemStack> into) {
        into.clear();
        for (int i = 0; i < c.getContainerSize(); i++) into.add(c.getItem(i).copy());
    }

    private static void compare(Container c, List<ItemStack> expected, String label) {
        for (int i = 0; i < c.getContainerSize(); i++)
            require(ItemStack.matches(c.getItem(i), expected.get(i)), label + " slot " + i);
    }

    private static void checkSpec(ItemStack stack, String spec, String label) {
        if (spec == null) {
            require(stack.isEmpty(), "unexpected " + label);
            return;
        }
        String[] parts = spec.split(" ");
        String id = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        int n = parts.length > 1 ? Integer.parseInt(parts[1]) : 1;
        require(id.equals(parts[0]) && stack.getCount() == n, label + " expected " + spec + " got " + id + " " + stack.getCount());
    }

    private void join(MinecraftServer server) {
        var profile = new GameProfile(uuid, "PracticeProbe");
        var list = server.getPlayerList();
        player = list.getPlayerForLogin(profile, ClientInformation.createDefault());
        var connection = new Connection(PacketFlow.SERVERBOUND);
        new EmbeddedChannel(connection);
        // Match a modded NeoForge login so entity attachment updates can reach the test client.
        NetworkRegistry.configureMockConnection(connection);
        list.placeNewPlayer(connection, player, CommonListenerCookie.createInitial(profile, false));
    }

    private void click() {
        var button = pos(station).offset(4, 0, 1);
        player.connection.teleport(button.getX() + 0.5, button.getY(), button.getZ() + 1.5, 0, 0);
        // An embedded client must acknowledge the server's last teleport before a use packet is legal.
        try {
            var id = player.connection.getClass().getDeclaredField("awaitingTeleport");
            id.setAccessible(true);
            player.connection.handleAcceptTeleportPacket(new ServerboundAcceptTeleportationPacket(id.getInt(player.connection)));
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
        var hit = new BlockHitResult(Vec3.atCenterOf(button).add(0, 0, 0.5), Direction.SOUTH, button, false);
        require(!player.level().getBlockState(button).getValue(BlockStateProperties.POWERED), "stuck button");
        pressedAt = player.level().getGameTime();
        player.connection.handleUseItemOn(new ServerboundUseItemOnPacket(InteractionHand.MAIN_HAND, hit, ++sequence));
        require(player.level().getBlockState(button).getValue(BlockStateProperties.POWERED), "button press rejected");
    }

    private void inspect(MinecraftServer server) {
        for (int i = 0; i < count(); i++) {
            var origin = pos(i);
            for (int offset : new int[]{-4, -2, -1, 1, 2, 3, 4}) {
                var at = origin.offset(offset, 1, 0);
                var be = server.overworld().getBlockEntity(at);
                require(be instanceof SignBlockEntity, "missing sign " + at);
                var text = ((SignBlockEntity)be).getFrontText().getMessages(false);
                for (int j = 0; j < 4; j++)
                    require(text[j].getString().equals(config.getProperty("sign" + i + "_" + offset + "_" + j)),
                            "wrong sign at " + at + " line " + j);
            }
            var c = barrel(server, i);
            for (int j = 0; j < 27; j++)
                checkSpec(c.getItem(j), config.getProperty("stock" + i + "_" + j), "barrel " + i + " slot " + j);
        }
    }

    private void finish(String result) {
        phase = Phase.DONE;
        try {
            Files.writeString(Path.of("probe.result"), result);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    private void advance(Phase next) {
        phase = next;
        ticks = 0;
    }

    private void checkReset(MinecraftServer server, boolean success) {
        var origin = pos(station);
        var level = server.overworld();
        var button = level.getBlockState(origin.offset(4, 0, 1));
        require(button.is(Blocks.STONE_BUTTON) && !button.getValue(BlockStateProperties.POWERED), "button not reusable");
        var control = level.getBlockEntity(origin.offset(4, 0, 0));
        require(control != null && control.saveWithFullMetadata(level.registryAccess()).getLong("LastExecution") > pressedAt,
                "command block did not execute");
        String expected = switch (phase) {
            case CARGO, NAMED -> "stock";
            case LATE_CELL -> "container";
            case OCCUPIED -> "occupied";
            case WALL -> "boundary";
            default -> "ready";
        };
        var feedback = server.getCommandStorage().get(ResourceLocation.fromNamespaceAndPath("practice", "reset"));
        require(expected.equals(feedback.getString("result")), "wrong feedback " + feedback.getString("result"));
        var floor = level.getBlockState(origin.offset(0, -1, -3));
        require(floor.is(success ? Blocks.GRASS_BLOCK : Blocks.DIAMOND_BLOCK), "wrong floor " + floor);
        compare(barrel(server, station), success ? original : guarded, "station stock");
        compare(barrel(server, (station + 1) % count()), neighbor, "neighbor stock");
        compare(player.getInventory(), carried, "player inventory");
        var box = new AABB(Vec3.atLowerCornerOf(origin.offset(-6, -2, -12)),
                           Vec3.atLowerCornerOf(origin.offset(7, 8, -1)));
        require(level.getEntitiesOfClass(ItemEntity.class, box).isEmpty(), "unexpected drops");
        if (success) require(level.getEntitiesOfClass(Mob.class, box).isEmpty(), "unexpected animals");
    }

    private void depleteAndPress(MinecraftServer server) {
        var c = barrel(server, station);
        c.removeItemNoUpdate(0);
        for (int i = 1; i < c.getContainerSize(); i++) {
            if (c.getItem(i).getCount() > 1) {
                c.removeItem(i, 1);
                break;
            }
        }
        server.overworld().setBlockAndUpdate(pos(station).offset(0, -1, -3), Blocks.DIAMOND_BLOCK.defaultBlockState());
        click();
    }

    private void tick(ServerTickEvent.Post event) {
        if (phase == Phase.DONE) return;
        try {
            var server = event.getServer();
            int settle = switch (phase) {
                case FRESH, MOVED, EMPTY -> 100;
                case START -> 60;
                default -> 40;
            };
            if (++ticks < settle) return;
            var hazard = pos(0).offset(5, 6, -3);
            var support = pos(0).offset(5, 0, -4);
            var level = server.overworld();
            switch (phase) {
                case START -> {
                    join(server);
                    advance(Phase.FRESH);
                }
                case FRESH -> {
                    inspect(server);
                    var inv = player.getInventory();
                    require(inv.selected == 0, "selected slot " + inv.selected);
                    require(player.distanceToSqr(Vec3.atCenterOf(pos(0).offset(0, 0, 4))) < 4, "spawn " + player.position());
                    for (int i = 0; i < inv.getContainerSize(); i++)
                        checkSpec(inv.getItem(i), config.getProperty("kit" + i), "initial inventory " + i);
                    var c = barrel(server, 0);
                    snapshot(c, original);
                    snapshot(barrel(server, 1), neighbor);
                    c.setItem(26, inv.removeItemNoUpdate(0));
                    var marker = new ItemStack(Items.DIAMOND, 3);
                    marker.set(DataComponents.CUSTOM_NAME, Component.literal("Keep this stack"));
                    inv.setItem(8, marker);
                    inv.selected = 8;
                    snapshot(inv, carried);
                    snapshot(c, guarded);
                    savedPosition = Vec3.atBottomCenterOf(pos(0).offset(3, 0, 3));
                    player.setPos(savedPosition);
                    server.getPlayerList().remove(player);
                    advance(Phase.RETURN);
                }
                case RETURN -> {
                    join(server);
                    advance(Phase.MOVED);
                }
                case MOVED -> {
                    // Observe before restoring, teleporting or selecting anything.
                    var inv = player.getInventory();
                    require(inv.getItem(0).isEmpty(), "primary slot refilled on rejoin");
                    compare(inv, carried, "resumed inventory");
                    require(inv.selected == 8 && player.distanceToSqr(savedPosition) < 0.1, "selection or position reset");
                    compare(barrel(server, 0), guarded, "resumed transfer");
                    level.setBlockAndUpdate(pos(0).offset(0, -1, -3), Blocks.DIAMOND_BLOCK.defaultBlockState());
                    click();
                    advance(Phase.CARGO);
                }
                case CARGO -> {
                    checkReset(server, false);
                    var c = barrel(server, 0);
                    player.getInventory().setItem(9, c.removeItemNoUpdate(26));
                    snapshot(player.getInventory(), carried);
                    var named = c.getItem(0).copy();
                    named.set(DataComponents.CUSTOM_NAME, Component.literal("Personal stock"));
                    c.setItem(0, named);
                    snapshot(c, guarded);
                    click();
                    advance(Phase.NAMED);
                }
                case NAMED -> {
                    checkReset(server, false);
                    var c = barrel(server, 0);
                    c.setItem(0, original.get(0).copy());
                    snapshot(c, guarded);
                    level.setBlockAndUpdate(hazard, Blocks.BARREL.defaultBlockState());
                    click();
                    advance(Phase.LATE_CELL);
                }
                case LATE_CELL -> {
                    checkReset(server, false);
                    require(level.getBlockState(hazard).is(Blocks.BARREL), "late container was erased");
                    level.removeBlock(hazard, false);
                    // Deliberately straddle the edge. Only the cow's bounding box enters the plot.
                    witness = new Cow(EntityType.COW, level);
                    witness.setNoAi(true);
                    witness.setPersistenceRequired();
                    witness.setPos(pos(0).getX() + 5.5, 64, pos(0).getZ() - 1.95);
                    require(level.addFreshEntity(witness), "cannot place animal");
                    click();
                    advance(Phase.OCCUPIED);
                }
                case OCCUPIED -> {
                    checkReset(server, false);
                    require(level.getEntity(witness.getUUID()) == witness && witness.isAlive(), "animal lost");
                    witness.setPos(Vec3.atBottomCenterOf(pos(0).offset(-6, 0, 2)));
                    // The support is disposable, the torch on its outer face is outside the reset volume.
                    level.setBlockAndUpdate(support, Blocks.STONE.defaultBlockState());
                    var torch = Blocks.WALL_TORCH.defaultBlockState().setValue(BlockStateProperties.HORIZONTAL_FACING,
                            Direction.EAST);
                    require(level.setBlockAndUpdate(support.east(), torch) && torch.canSurvive(level, support.east()),
                            "invalid wall attachment setup");
                    click();
                    advance(Phase.WALL);
                }
                case WALL -> {
                    checkReset(server, false);
                    inspect(server);
                    require(level.getBlockState(support).is(Blocks.STONE)
                            && level.getBlockState(support.east()).is(Blocks.WALL_TORCH), "wall attachment lost");
                    level.removeBlock(support.east(), false);
                    depleteAndPress(server);
                    advance(Phase.RESTORED);
                }
                case RESTORED -> {
                    checkReset(server, true);
                    require(level.getBlockState(support).isAir(), "inside support not cleared after safe retry");
                    click();
                    advance(Phase.REPEAT);
                }
                case REPEAT -> {
                    checkReset(server, true);
                    // This disposable player's deliberately empty inventory defeats a fallback grant.
                    player.getInventory().clearContent();
                    snapshot(player.getInventory(), carried);
                    server.getPlayerList().remove(player);
                    advance(Phase.EMPTY_LOGIN);
                }
                case EMPTY_LOGIN -> {
                    join(server);
                    advance(Phase.EMPTY);
                }
                case EMPTY -> {
                    require(player.getInventory().isEmpty(), "empty inventory refilled on rejoin");
                    checkReset(server, true);
                    depleteAndPress(server);
                    advance(Phase.NEXT);
                }
                case NEXT -> {
                    checkReset(server, true);
                    click();
                    advance(Phase.AGAIN);
                }
                case AGAIN -> {
                    checkReset(server, true);
                    require(level.getEntity(witness.getUUID()) == witness && witness.isAlive(), "nearby animal lost");
                    if (++station < count()) {
                        snapshot(barrel(server, station), original);
                        snapshot(barrel(server, (station + 1) % count()), neighbor);
                        depleteAndPress(server);
                        advance(Phase.NEXT);
                    } else {
                        server.getPlayerList().remove(player);
                        finish("PASS " + count() + " stations, signs, stock, kit, transfers, refusals, wall attachment, animal safety, repeated resets at every station and rejoin");
                    }
                }
                default -> throw new IllegalStateException("Unexpected phase");
            }
        } catch (Throwable e) {
            e.printStackTrace();
            finish("FAIL station=" + station + " phase=" + phase + " " + e);
        }
    }
}
