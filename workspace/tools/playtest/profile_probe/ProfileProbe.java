package local.profileprobe;

import java.nio.file.*;
import java.util.*;
import java.util.concurrent.CompletableFuture;
import java.util.function.Consumer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.KeyMapping;
import net.j40climb.mallet.client.WorkshopTarget;
import net.j40climb.mallet.edit.Plan.Point;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.core.*;
import net.minecraft.core.registries.*;
import net.minecraft.resources.Identifier;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.*;
import net.minecraft.world.item.*;
import net.minecraft.world.level.*;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.levelgen.WorldOptions;
import net.minecraft.world.level.levelgen.presets.WorldPresets;
import net.minecraft.world.phys.*;
import net.minecraft.server.level.ServerPlayer;
import net.j40climb.hammer.common.item.hammer.HammerStage;
import net.j40climb.hammer.common.item.abilities.data.*;
import net.j40climb.hammer.setup.HammerRegistry;

final class ProfileProbe {
    static final String phase = System.getProperty("profileprobe.phase");
    static final boolean reopen = "reopen".equals(phase);
    static boolean introduction;
    static final BlockPos LINE = new BlockPos(-3, 101, 0);

    static void verifyLine(Level world, boolean built) {
        for (int z = -1; z <= 3; z++) {
            BlockPos cell = LINE.south(z);
            boolean inside = z >= 0 && z <= 2;
            check(inside && built ? world.getBlockState(cell).is(Blocks.RED_WOOL) : world.isEmptyBlock(cell),
                    "unexpected Mallet result " + cell);
            if (inside) check(world.getBlockState(cell.west()).is(Blocks.STONE), "damaged support " + cell);
        }
    }

    static void verifyCut(Level world) {
        for (int x = -2; x <= 2; x++) for (int y = -2; y <= 2; y++) for (int z = 0; z <= 1; z++) {
            var state = world.getBlockState(WALL.offset(x, y, z));
            boolean cut = Math.abs(x) <= 1 && Math.abs(y) <= 1 && z == 0;
            check(cut ? state.isAir() : state.is(Blocks.STONE), "bad Hammer region " + x + "," + y + "," + z + " " + state);
        }
    }

    static boolean preview(Minecraft m, int last, boolean pinned) {
        // waitingForPreview() handles actual clicks and can consume a pending request.
        // Poll only the rendered plan and the tool ray until the in-game gesture.
        var ghost = WorkshopTarget.preview();
        var hit = net.j40climb.mallet.ToolTarget.pick(m.player);
        if (wait == 100) note("Mallet ray " + hit + " preview " + ghost);
        if (hit == null || !hit.getBlockPos().equals(LINE.west().south(last))
                || ghost == null || !ghost.message().isBlank() || !ghost.mode().equals("line")
                || !ghost.vertices().equals(pinned ? List.of(LINE) : List.of()) || ghost.placements().size() != last + 1) return false;
        for (int z = 0; z <= last; z++) {
            if (!"minecraft:red_wool".equals(ghost.placements().get(new Point(-3, 101, z)))) return false;
        }
        return true;
    }

    static int step, wait, id;
    static long start;
    static boolean done;
    static String log = "";
    static CompletableFuture<Void> pending;
    static final BlockPos WALL = new BlockPos(0, 101, 4);
    static final BlockPos TILE = new BlockPos(0, 100, 2);
    static final InteractionHand HAND = InteractionHand.MAIN_HAND;

    static Item item(String s) {
        return BuiltInRegistries.ITEM.getOptional(Identifier.parse(s)).orElseThrow();
    }

    static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    static void note(String message) {
        log += message + "\n";
        System.out.println("[profileprobe] " + message);
    }

    static void advance(String message) {
        note(step + " " + message);
        step++;
        wait = 0;
    }

    static void server(Minecraft m, Consumer<ServerPlayer> op, String label) {
        var sv = m.getSingleplayerServer();
        var uuid = m.player.getUUID();
        pending = sv.submit(() -> { op.accept(sv.getPlayerList().getPlayer(uuid)); });
        advance(label);
    }

    static void finish(Minecraft m, String result) {
        done = true;
        System.out.println("[profileprobe] " + result);
        try {
            Files.writeString(m.gameDirectory.toPath().resolve("probe-" + phase + ".txt"), result + "\n" + log);
        } catch (Exception e) {
            e.printStackTrace();
        }
        m.stop();
    }

    static boolean ready(Minecraft m) {
        return m.level != null && m.player != null && m.gameMode != null && m.getSingleplayerServer() != null
                && m.screen == null && m.getOverlay() == null;
    }

    static void tick(Minecraft m) {
        if (done) return;
        try {
            wait++;
            if (wait == 1 || wait % 300 == 0) {
                System.out.println("[profileprobe] waiting " + step + " " + wait + " screen="
                        + (m.screen == null ? "none" : m.screen.getClass().getSimpleName()));
            }
            check(wait < 1200, "stage timeout " + step + " screen=" + (m.screen == null?"none":m.screen.getClass().getName()));
            if (step > 0 && m.player != null && m.level != null && m.screen != null && m.screen.isPauseScreen()
                    && wait >= 340 && !m.screen.getClass().getSimpleName().equals("LevelLoadingScreen"))
                throw new AssertionError("Paused by " + m.screen.getClass().getName());
            if (pending != null) {
                if (!pending.isDone()) return;
                pending.join();
                pending = null;
            }
            if (step == 0) {
                if (!(m.screen instanceof TitleScreen title) || m.getOverlay() != null || wait < 15) return;
                if (reopen) {
                    check(Files.exists(m.gameDirectory.toPath().resolve("saves/ProfileProbe/level.dat")), "missing save");
                    advance("opening saved probe without setup");
                    m.createWorldOpenFlows().openWorld("ProfileProbe", () -> finish(m, "FAIL opening save"));
                    return;
                }
                check(!Files.exists(m.gameDirectory.toPath().resolve("saves/ProfileProbe")), "requires fresh save");
                var settings = new LevelSettings("ProfileProbe", GameType.CREATIVE, LevelSettings.DifficultySettings.DEFAULT, true, WorldDataConfiguration.DEFAULT);
                advance("creating disposable creative flat world");
                m.createWorldOpenFlows().createFreshLevel("ProfileProbe", settings, new WorldOptions(804, false, false), r -> r.lookupOrThrow(Registries.WORLD_PRESET).getOrThrow(WorldPresets.FLAT).value().createWorldDimensions(), title);
                return;
            }
            if (step == 1 && m.player != null && m.level != null && m.screen != null && m.screen.getClass().getName().equals("com.moulberry.axiom.screen.AxiomIntroductionScreen")) {
                check(!introduction && !reopen, "unexpected repeated introduction");
                introduction = true;
                note("Dismiss first-run Axiom introduction in disposable world");
                m.setScreen(null);
                return;
            }
            if (!ready(m)) return;
            if (step == 1 && m.player.tickCount >= 35) {
                check(introduction == (!reopen && "fabric".equals(System.getProperty("profileprobe.loader"))), "wrong Axiom state");
                if (reopen) {
                    verifyLine(m.level, true);
                    verifyCut(m.level);
                    server(m, p -> {verifyLine(p.level(), true); verifyCut(p.level()); }, "recheck saved Mallet and Hammer on server");
                    return;
                }
            }
            if (reopen) {
                if (step == 2) finish(m, "PASS profileprobe " + phase);
                return;
            }
            switch (step) {
                case 1 -> {
                    if (m.player.tickCount < 35) return;
                    server(m, p -> {
                        var w = p.level();
                        start = w.getGameTime();
                        check(p.isCreative(), "wrong mode");
                        for (int x = -4; x <= 4; x++) for (int z = -3; z <= 6; z++) w.setBlockAndUpdate(new BlockPos(x, 99, z), Blocks.STONE.defaultBlockState());
                        p.teleportTo(w, 0.5, 100, 0.5, Set.of(), 0, 0, true);
                        p.getInventory().clearContent();
                        p.getInventory().setSelectedSlot(0);
                        p.getInventory().setItem(0, new ItemStack(item("florafauna:teal_moss_block")));
                        p.getInventory().setItem(1, new ItemStack(item("block_and_brush:creative_mallet")));
                        p.getInventory().setItem(2, new ItemStack(item("wands:creative_wand")));
                        p.inventoryMenu.broadcastChanges();
                    }, "prepare elevated platform and hotbar");
                }
                case 2 -> {
                    if (!m.player.onGround() || Math.abs(m.player.getY() - 100) > 0.1 || !m.level.getBlockState(TILE.below()).is(Blocks.STONE) || !m.player.getMainHandItem().is(item("florafauna:teal_moss_block"))) return;
                    check(m.player.getInventory().getItem(1).is(item("block_and_brush:creative_mallet")) && m.player.getInventory().getItem(2).is(item("wands:creative_wand")), "missing tools in client inventory");
                    check(m.level.getBlockState(TILE).isAir(), "tile occupied");
                    var hit = new BlockHitResult(Vec3.atBottomCenterOf(TILE), Direction.UP, TILE.below(), false);
                    check(m.gameMode.useItemOn(m.player, HAND, hit).consumesAction(), "placement refused");
                    advance("received client tools and placed FloraFauna teal moss");
                }
                case 3 -> {
                    if (wait < 12 || !m.level.getBlockState(TILE).is(item("florafauna:teal_moss_block") instanceof BlockItem b ? b.getBlock():Blocks.BARRIER)) return;
                    server(m, p -> {
                        var w = p.level();
                        check(w.getBlockState(TILE).is(((BlockItem) item("florafauna:teal_moss_block")).getBlock()), "server missing placed moss");
                        var type = BuiltInRegistries.ENTITY_TYPE.getOptional(Identifier.parse("frenchies:frenchie")).orElseThrow();
                        var dog = (TamableAnimal) type.create(w, EntitySpawnReason.COMMAND);
                        dog.setPos(2, 100, 0.5);
                        dog.tame(p);
                        dog.setOrderedToSit(false);
                        check(w.addFreshEntity(dog), "spawn refused");
                        id = dog.getId();
                        p.setItemInHand(HAND, ItemStack.EMPTY);
                        p.inventoryMenu.broadcastChanges();
                    }, "verified placed block server-side and spawned owned Frenchie");
                }
                case 4 -> {
                    if (wait < 6 || !m.player.getMainHandItem().isEmpty() || !(m.level.getEntity(id) instanceof TamableAnimal dog)) return;
                    check(dog.isTame() && !dog.isInSittingPose(), "bad dog before interaction");
                    m.gameMode.interact(m.player, dog, new EntityHitResult(dog, dog.position().add(0, 0.25, 0)), HAND);
                    advance("asked Frenchie to sit via client");
                }
                case 5 -> {
                    if (wait < 12 || !(m.level.getEntity(id) instanceof TamableAnimal dog) || !dog.isInSittingPose()) return;
                    server(m, p -> {
                        var w = p.level();
                        check(((TamableAnimal) w.getEntity(id)).isOrderedToSit(), "Frenchie did not sit on server");
                        for (int z = 0; z <= 2; z++) w.setBlockAndUpdate(LINE.west().south(z), Blocks.STONE.defaultBlockState());
                        verifyLine(w, false);
                        p.setGameMode(GameType.SURVIVAL);
                        p.setItemInHand(HAND, p.getInventory().getItem(1).copy());
                        p.getInventory().setItem(1, ItemStack.EMPTY);
                        p.setItemInHand(InteractionHand.OFF_HAND, new ItemStack(Blocks.RED_WOOL));
                        p.inventoryMenu.broadcastChanges();
                    }, "Frenchie sit confirmed, equip Creative Mallet and one offhand wool in Survival");
                    m.player.setYRot(90);
                }
                case 6 -> {
                    if (m.player.isCreative() || !m.player.getMainHandItem().is(item("block_and_brush:creative_mallet"))
                            || !preview(m, 0, false)) return;
                    verifyLine(m.level, false);
                    KeyMapping.click(m.options.keyAttack.getDefaultKey());
                    advance("pin the first cell with Attack");
                }
                case 7 -> {
                    if (!preview(m, 0, true)) return;
                    // Looking west at x=-3, 3.5 * tan(30 degrees) advances the hit by two cells.
                    m.player.setYRot(60);
                    advance("aim two cells south");
                }
                case 8 -> {
                    if (!preview(m, 2, true)) return;
                    verifyLine(m.level, false);
                    server(m, p -> verifyLine(p.level(), false), "confirm preview alone did not build");
                }
                case 9 -> {
                    if (!preview(m, 2, true)) return;
                    KeyMapping.click(m.options.keyUse.getDefaultKey());
                    advance("confirm three-cell Mallet line with Use");
                }
                case 10 -> {
                    if (wait < 12 || !m.level.getBlockState(LINE.south(2)).is(Blocks.RED_WOOL)) return;
                    verifyLine(m.level, true);
                    m.player.setYRot(0);
                    server(m, p -> {
                        var w = p.level();
                        verifyLine(w, true);
                        check(p.getOffhandItem().is(Blocks.RED_WOOL.asItem()), "lost sample");
                        p.setItemInHand(InteractionHand.OFF_HAND, ItemStack.EMPTY);
                        for (int x = -2; x <= 2; x++) for (int y = -2; y <= 2; y++) for (int z = 0; z <= 1; z++)
                            w.setBlockAndUpdate(WALL.offset(x, y, z), Blocks.STONE.defaultBlockState());
                        var tool = HammerStage.TEMPEST.createStack(p.registryAccess());
                        tool.enchant(p.registryAccess().lookupOrThrow(Registries.ENCHANTMENT).getOrThrow(net.minecraft.world.item.enchantment.Enchantments.EFFICIENCY), 5);
                        tool.set(HammerRegistry.MULTI_BLOCK_MINING.get(), new MiningModeData(MiningShape.FLAT_3X3, 1, 64, true));
                        tool.set(HammerRegistry.TOOL_CONFIG.get(), tool.get(HammerRegistry.TOOL_CONFIG.get()).withMiningSpeed(MiningSpeed.INSTABREAK));
                        p.setItemInHand(HAND, tool);
                        p.inventoryMenu.broadcastChanges();
                    }, "Mallet line confirmed on client and server, prepare 5x5 stone wall and 3x3 Hammer");
                }
                case 11 -> {
                    if (wait < 12 || m.player.isCreative() || !m.player.getMainHandItem().has(HammerRegistry.MULTI_BLOCK_MINING.get())) return;
                    if (!(m.hitResult instanceof BlockHitResult h) || !h.getBlockPos().equals(WALL) || h.getDirection() != Direction.NORTH) return;
                    for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) check(m.level.getBlockState(WALL.offset(x, y, 0)).is(Blocks.STONE), "incomplete wall");
                    check(m.gameMode.startDestroyBlock(WALL, Direction.NORTH), "client strike refused");
                    advance("attacked stone wall once from client");
                }
                case 12 -> {
                    if (wait < 20 || !m.level.getBlockState(WALL).isAir()) return;
                    server(m, p -> {
                        var w = p.level();
                        verifyCut(w);
                        check(w.getGameTime() > start + 30, "world tick progression");
                    }, "verify exact 3x3, perimeter, backing and tick progression");
                }
                case 13 -> {
                    verifyCut(m.level);
                    finish(m, "PASS profileprobe " + phase);
                }
            }
        } catch (Throwable t) {
            t.printStackTrace();
            finish(m, "FAIL step " + step + " " + t);
        }
    }
}
