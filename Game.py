"""CuteGame - modernized doodle-jump style project."""

import random
import sys
from pathlib import Path

import pygame
from pygame.locals import K_ESCAPE, K_LEFT, K_RIGHT, K_SPACE, KEYDOWN, KEYUP, MOUSEBUTTONDOWN, QUIT, VIDEORESIZE


BASE_DIR = Path(__file__).resolve().parent
TEXTURE_DIR = BASE_DIR / "textures"
SCORES_PATH = BASE_DIR / "Game_Scores.txt"

MENU_SIZE = (500, 500)
SCORES_SIZE = (700, 520)
INITIAL_GAME_WIDTH = 400
GAME_HEIGHT = 790
FPS = 60
ACC = 0.5
FRIC = -0.12
GRAVITY = 0.5
MAX_SCORES = 200

vec = pygame.math.Vector2


class ScoreManager:
    """File-backed helper that keeps only the top N scores."""

    def __init__(self, path: Path, max_entries: int = MAX_SCORES) -> None:
        self.path = path
        self.max_entries = max_entries
        self.path.touch(exist_ok=True)

    def _read_scores(self) -> list[tuple[str, int]]:
        scores: list[tuple[str, int]] = []
        converted_entries: list[tuple[str, int]] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for idx, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                if "|" in line:
                    name, raw_score = line.split("|", 1)
                    try:
                        scores.append((name or "Player", int(raw_score)))
                    except ValueError:
                        continue
                else:
                    try:
                        score_value = int(line)
                    except ValueError:
                        continue
                    placeholder = f"LegacyPlayer{idx:03d}"
                    converted_entries.append((placeholder, score_value))
        if converted_entries:
            scores.extend(converted_entries)
            scores.sort(key=lambda item: item[1], reverse=True)
            self._write_scores(scores)
        return scores

    def _write_scores(self, scores: list[tuple[str, int]]) -> None:
        with self.path.open("w", encoding="utf-8") as handle:
            for name, value in scores:
                handle.write(f"{name}|{value}\n")

    def record(self, value: int, name: str) -> None:
        entries = self._read_scores()
        entries.append((name or "Player", int(value)))
        entries.sort(key=lambda item: item[1], reverse=True)
        entries = entries[: self.max_entries]
        self._write_scores(entries)

    def top_scores(self, limit: int = 6) -> list[tuple[str, int]]:
        scores = sorted(self._read_scores(), key=lambda item: item[1], reverse=True)
        return scores[:limit]


def load_assets() -> dict[str, pygame.Surface]:
    def load_image(name: str, use_alpha: bool = False) -> pygame.Surface:
        surface = pygame.image.load(str(TEXTURE_DIR / name))
        return surface.convert_alpha() if use_alpha else surface.convert()

    assets = {
        "background": load_image("Background.png"),
        "menu_background": load_image("MenuBackground.png"),
        "player": load_image("CharacterCube.png", use_alpha=True),
        "platform": load_image("Platform.png", use_alpha=True),
        "floor": load_image("Floor.png", use_alpha=True),
        "button_primary": load_image("Clickable1.png", use_alpha=True),
        "button_secondary": load_image("Clickable2.png", use_alpha=True),
        "button_small_primary": load_image("SmallClickable1.png", use_alpha=True),
        "button_small_secondary": load_image("SmallClickable2.png", use_alpha=True),
    }
    return assets


class Platform(pygame.sprite.Sprite):
    def __init__(
        self,
        surface: pygame.Surface,
        center: tuple[float, float],
        bounds_width: int,
        speed: int = 0,
        static: bool = False,
    ) -> None:
        super().__init__()
        self.surf = surface
        self.rect = self.surf.get_rect(center=center)
        self.speed = speed if not static else 0
        self.static = static
        self.point = not static
        self.bounds_width = bounds_width

    def set_bounds(self, width: int) -> None:
        self.bounds_width = width

    def move(self) -> None:
        if self.static or self.speed == 0:
            return
        self.rect.move_ip(self.speed, 0)
        if self.speed > 0 and self.rect.left > self.bounds_width:
            self.rect.right = 0
        elif self.speed < 0 and self.rect.right < 0:
            self.rect.left = self.bounds_width


class PlatformFactory:
    def __init__(self, assets: dict[str, pygame.Surface]) -> None:
        self.platform_image = assets["platform"]
        self.floor_image = assets["floor"]
        self.height = GAME_HEIGHT

    def _scaled_surface(self, base: pygame.Surface, size: tuple[int, int]) -> pygame.Surface:
        return pygame.transform.smoothscale(base, size)

    def create_floor(self, bounds_width: int) -> Platform:
        surface = self._scaled_surface(self.floor_image, (bounds_width, 20))
        center = (bounds_width / 2, self.height - 10)
        return Platform(surface, center, bounds_width=bounds_width, static=True)

    def random_platform(self, y_bounds: tuple[int, int], bounds_width: int) -> Platform:
        plat_width = random.randint(50, 100)
        plat_height = 12
        surface = self._scaled_surface(self.platform_image, (plat_width, plat_height))
        min_x = plat_width // 2
        max_x = max(min_x, bounds_width - plat_width // 2)
        if max_x <= min_x:
            x = bounds_width // 2
        else:
            x = random.randint(min_x, max_x)
        y = random.randint(y_bounds[0], y_bounds[1])
        speed = random.randint(-1, 1)
        return Platform(surface, (x, y), bounds_width=bounds_width, speed=speed)


def platform_overlaps(candidate: Platform, group: pygame.sprite.Group) -> bool:
    for entity in group:
        if candidate.rect.colliderect(entity.rect):
            return True
        vertical_gap = abs(candidate.rect.top - entity.rect.bottom)
        overlap_gap = abs(candidate.rect.bottom - entity.rect.top)
        if vertical_gap < 40 and overlap_gap < 40:
            return True
    return False


class Player(pygame.sprite.Sprite):
    def __init__(self, surface: pygame.Surface, bounds_width: int) -> None:
        super().__init__()
        self.base_surf = surface.copy()
        self.surf = self.base_surf
        self.rect = self.surf.get_rect()
        self.bounds_width = bounds_width
        self.bounds_height = GAME_HEIGHT
        self.pos = vec((10, self.bounds_height - 40))
        self.vel = vec(0, 0)
        self.acc = vec(0, 0)
        self.jumping = False
        self.double_charges = 1
        self.score = 0
        self.angle = 0.0
        self.target_angle = 0.0
        self.rotation_speed = 12.0
        self._rendered_angle = 0.0
        self.last_direction = 1

    def set_bounds(self, width: int) -> None:
        self.bounds_width = max(1, width)

    def move(self, pressed_keys: pygame.key.ScancodeWrapper) -> None:
        self.acc = vec(0, GRAVITY)
        left_pressed = pressed_keys[K_LEFT]
        right_pressed = pressed_keys[K_RIGHT]
        if left_pressed:
            self.acc.x = -ACC
        if right_pressed:
            self.acc.x = ACC
        if left_pressed and not right_pressed:
            self.last_direction = -1
        elif right_pressed and not left_pressed:
            self.last_direction = 1
        self.acc.x += self.vel.x * FRIC
        self.vel += self.acc
        self.pos += self.vel + 0.5 * self.acc
        if self.pos.x > self.bounds_width:
            self.pos.x = 0
        if self.pos.x < 0:
            self.pos.x = self.bounds_width
        self.rect.midbottom = self.pos
        self._update_rotation_surface()

    def jump(self, platforms: pygame.sprite.Group) -> None:
        hits = pygame.sprite.spritecollide(self, platforms, False)
        started_jump = False
        if hits and not self.jumping:
            self.jumping = True
            self.vel.y = -15
            started_jump = True
        elif self.double_charges > 0:
            self.jumping = True
            self.vel.y = -15
            self.double_charges -= 1
            started_jump = True
        if started_jump:
            rotation_step = 90.0 if self.last_direction <= 0 else -90.0
            self.target_angle += rotation_step

    def cancel_jump(self) -> None:
        if self.jumping:
            if self.vel.y < -3:
                self.vel.y = -3

    def update(self, platforms: pygame.sprite.Group) -> None:
        hits = pygame.sprite.spritecollide(self, platforms, False)
        if self.vel.y > 0 and hits:
            target = hits[0]
            if self.pos.y < target.rect.bottom:
                if target.point:
                    target.point = False
                    self.score += 1
                    self.double_charges += 1
                self.pos.y = target.rect.top + 1
                self.vel.y = 0
                self.jumping = False

    def _update_rotation_surface(self) -> None:
        """Animate sprite rotation toward the target angle."""
        if abs(self.angle - self.target_angle) < 0.1:
            self.angle = self.target_angle
        elif self.angle < self.target_angle:
            self.angle = min(self.angle + self.rotation_speed, self.target_angle)
        else:
            self.angle = max(self.angle - self.rotation_speed, self.target_angle)
        if self._rendered_angle == self.angle:
            return
        midbottom = self.rect.midbottom
        self.surf = pygame.transform.rotate(self.base_surf, self.angle)
        self.rect = self.surf.get_rect()
        self.rect.midbottom = midbottom
        self._rendered_angle = self.angle


class GameSession:
    def __init__(
        self,
        assets: dict[str, pygame.Surface],
        score_manager: ScoreManager,
        display_frames: bool,
        font: pygame.font.Font,
        player_name: str,
    ) -> None:
        self.assets = assets
        self.score_manager = score_manager
        self.display_frames = display_frames
        self.font = font
        self.clock = pygame.time.Clock()
        self.factory = PlatformFactory(self.assets)
        self.player_name = player_name or "Player"
        self.world_width = INITIAL_GAME_WIDTH
        self.world_height = GAME_HEIGHT
        self.screen: pygame.Surface | None = None
        self.background_surface: pygame.Surface | None = None
        self.floor: Platform | None = None

    def run(self) -> str:
        screen = pygame.display.set_mode((self.world_width, self.world_height), pygame.RESIZABLE)
        pygame.display.set_caption("CuteGame - Jump!")
        self.screen = screen
        self._update_background()
        player = Player(self.assets["player"], self.world_width)
        platforms = pygame.sprite.Group()
        all_sprites = pygame.sprite.Group()
        self.floor = self.factory.create_floor(self.world_width)
        platforms.add(self.floor)
        all_sprites.add(self.floor)
        all_sprites.add(player)
        for _ in range(random.randint(6, 12)):
            plat = self._spawn_platform((50, self.world_height - 30), platforms)
            platforms.add(plat)
            all_sprites.add(plat)

        running = True
        while running:
            pressed = pygame.key.get_pressed()
            for event in pygame.event.get():
                if event.type == QUIT:
                    self._persist_score(player.score)
                    return "QUIT"
                if event.type == VIDEORESIZE:
                    self._handle_resize(event.w, player, platforms)
                    screen = self.screen  # refresh local reference
                    continue
                if event.type == KEYDOWN:
                    if event.key == K_ESCAPE:
                        action = self._pause_menu(screen)
                        if action == "QUIT":
                            self._persist_score(player.score)
                            return "MENU"
                        continue
                    if event.key == K_SPACE:
                        player.jump(platforms)
                if event.type == KEYUP and event.key == K_SPACE:
                    player.cancel_jump()

            player.move(pressed)
            player.update(platforms)

            if player.rect.top <= self.world_height / 3:
                player.pos.y += abs(player.vel.y)
                for plat in platforms:
                    plat.rect.y += abs(player.vel.y)
                    if plat.rect.top >= self.world_height:
                        plat.kill()

            self._generate_platforms(platforms, all_sprites)

            if self.background_surface is None:
                self._update_background()
            screen.blit(self.background_surface, (0, 0))
            score_text = self.font.render(str(player.score), True, (0, 0, 0))
            score_rect = score_text.get_rect(center=(self.world_width / 2, 20))
            screen.blit(score_text, score_rect)
            double_text = self.font.render(f"Double: {player.double_charges}", True, (0, 0, 0))
            screen.blit(double_text, (10, 40))
            if self.display_frames:
                fps = int(self.clock.get_fps())
                fps_text = self.font.render(str(fps), True, (0, 0, 0))
                screen.blit(fps_text, (10, 10))

            for entity in all_sprites:
                if entity is player:
                    screen.blit(entity.surf, entity.rect)
                    continue
                entity.move()
                screen.blit(entity.surf, entity.rect)

            pygame.display.flip()
            self.clock.tick(FPS)

            if player.rect.top > self.world_height:
                self._persist_score(player.score)
                running = False

        return "MENU"

    def _spawn_platform(
        self,
        y_bounds: tuple[int, int],
        existing: pygame.sprite.Group,
    ) -> Platform:
        candidate = self.factory.random_platform(y_bounds, self.world_width)
        attempts = 0
        while platform_overlaps(candidate, existing) and attempts < 10:
            candidate = self.factory.random_platform(y_bounds, self.world_width)
            attempts += 1
        return candidate

    def _generate_platforms(
        self,
        platforms: pygame.sprite.Group,
        all_sprites: pygame.sprite.Group,
    ) -> None:
        while len(platforms) < 10:
            plat = self._spawn_platform((-50, 0), platforms)
            platforms.add(plat)
            all_sprites.add(plat)

    def _persist_score(self, score: int) -> None:
        self.score_manager.record(score, self.player_name)

    def _pause_menu(self, screen: pygame.Surface) -> str:
        overlay = pygame.Surface((self.world_width, self.world_height))
        overlay.set_alpha(180)
        overlay.fill((0, 0, 0))
        screen.blit(overlay, (0, 0))
        menu_width = 240
        left = int(self.world_width / 2 - menu_width / 2)
        resume_rect = pygame.Rect(left, int(self.world_height / 2 - 60), menu_width, 50)
        quit_rect = pygame.Rect(left, int(self.world_height / 2 + 20), menu_width, 50)
        pygame.draw.rect(screen, (0, 200, 0), resume_rect, border_radius=8)
        pygame.draw.rect(screen, (200, 0, 0), quit_rect, border_radius=8)
        pause_font = pygame.font.SysFont("Verdana", 30)
        title = pause_font.render("Paused", True, (255, 255, 255))
        screen.blit(title, (self.world_width / 2 - title.get_width() / 2, self.world_height / 2 - 140))
        resume_text = self.font.render("Resume", True, (0, 0, 0))
        quit_text = self.font.render("Quit", True, (0, 0, 0))
        screen.blit(resume_text, (resume_rect.x + 50, resume_rect.y + 15))
        screen.blit(quit_text, (quit_rect.x + 80, quit_rect.y + 15))
        pygame.display.flip()
        while True:
            for event in pygame.event.get():
                if event.type == QUIT:
                    return "QUIT"
                if event.type == KEYDOWN:
                    if event.key == K_ESCAPE:
                        return "RESUME"
                if event.type == MOUSEBUTTONDOWN and event.button == 1:
                    mx, my = pygame.mouse.get_pos()
                    if resume_rect.collidepoint((mx, my)):
                        return "RESUME"
                    if quit_rect.collidepoint((mx, my)):
                        return "QUIT"

    def _handle_resize(self, new_width: int, player: Player, platforms: pygame.sprite.Group) -> None:
        min_width = 300
        new_width = max(min_width, new_width)
        if new_width == self.world_width:
            return
        self.world_width = new_width
        self.screen = pygame.display.set_mode((self.world_width, self.world_height), pygame.RESIZABLE)
        self._update_background()
        player.set_bounds(self.world_width)
        player.pos.x = max(0, min(player.pos.x, self.world_width))
        player.rect.midbottom = player.pos
        self._resize_floor()
        for plat in platforms:
            plat.set_bounds(self.world_width)

    def _resize_floor(self) -> None:
        if not self.floor:
            return
        surface = pygame.transform.smoothscale(self.assets["floor"], (self.world_width, 20))
        self.floor.surf = surface
        self.floor.rect = self.floor.surf.get_rect(center=(self.world_width / 2, self.world_height - 10))
        self.floor.set_bounds(self.world_width)

    def _update_background(self) -> None:
        self.background_surface = pygame.transform.smoothscale(
            self.assets["background"], (self.world_width, self.world_height)
        )


class GameApp:
    def __init__(self, player_name: str) -> None:
        pygame.init()
        pygame.display.set_caption("CuteGame")
        self.clock = pygame.time.Clock()
        self.screen = pygame.display.set_mode(MENU_SIZE)
        self.font = pygame.font.SysFont("Verdana", 20)
        self.assets = load_assets()
        self.score_manager = ScoreManager(SCORES_PATH)
        self.display_frames = False
        self.state = "MENU"
        self.player_name = player_name or "Player"

    def run(self) -> None:
        while self.state != "QUIT":
            if self.state == "MENU":
                self.state = self._run_menu()
            elif self.state == "OPTIONS":
                self.state = self._run_options()
            elif self.state == "SCORES":
                self.state = self._run_scores()
            elif self.state == "GAME":
                session = GameSession(
                    self.assets,
                    self.score_manager,
                    self.display_frames,
                    self.font,
                    self.player_name,
                )
                self.state = session.run()
            else:
                self.state = "QUIT"
        pygame.quit()
        sys.exit()

    def _ensure_screen(self, size: tuple[int, int]) -> None:
        if self.screen.get_size() != size:
            self.screen = pygame.display.set_mode(size)

    def _run_menu(self) -> str:
        self._ensure_screen(MENU_SIZE)
        while True:
            click = False
            for event in pygame.event.get():
                if event.type == QUIT:
                    return "QUIT"
                if event.type == KEYDOWN and event.key == K_ESCAPE:
                    return "QUIT"
                if event.type == MOUSEBUTTONDOWN and event.button == 1:
                    click = True
            self.screen.blit(self.assets["menu_background"], (0, 0))
            buttons = {
                "GAME": pygame.Rect(50, 100, 200, 50),
                "OPTIONS": pygame.Rect(50, 200, 200, 50),
                "QUIT": pygame.Rect(50, 300, 200, 50),
            }
            mx, my = pygame.mouse.get_pos()
            for label, rect in buttons.items():
                color = (0, 255, 0) if label != "QUIT" else (255, 0, 0)
                pygame.draw.rect(self.screen, color, rect, border_radius=6)
                text = label.title() if label != "GAME" else "Play"
                self._draw_text(text, rect.x + 10, rect.y + 15)
                if rect.collidepoint((mx, my)) and click:
                    return label
            pygame.display.flip()
            self.clock.tick(FPS)

    def _run_options(self) -> str:
        self._ensure_screen(MENU_SIZE)
        while True:
            click = False
            for event in pygame.event.get():
                if event.type == QUIT:
                    return "QUIT"
                if event.type == KEYDOWN and event.key == K_ESCAPE:
                    return "MENU"
                if event.type == MOUSEBUTTONDOWN and event.button == 1:
                    click = True
            self.screen.blit(self.assets["menu_background"], (0, 0))
            buttons = {
                "FPS": pygame.Rect(250, 100, 200, 50),
                "SCORES": pygame.Rect(250, 200, 200, 50),
                "MENU": pygame.Rect(250, 300, 200, 50),
            }
            mx, my = pygame.mouse.get_pos()
            for label, rect in buttons.items():
                color = (0, 255, 0) if label != "MENU" else (255, 0, 0)
                pygame.draw.rect(self.screen, color, rect, border_radius=6)
                text_map = {
                    "FPS": f"FPS Toggle ({'On' if self.display_frames else 'Off'})",
                    "SCORES": "Scoreboard",
                    "MENU": "Back",
                }
                self._draw_text(text_map[label], rect.x + 10, rect.y + 15)
                if rect.collidepoint((mx, my)) and click:
                    if label == "FPS":
                        self.display_frames = not self.display_frames
                    else:
                        return label if label != "MENU" else "MENU"
            pygame.display.flip()
            self.clock.tick(FPS)

    def _run_scores(self) -> str:
        self._ensure_screen(SCORES_SIZE)
        while True:
            click = False
            for event in pygame.event.get():
                if event.type == QUIT:
                    return "QUIT"
                if event.type == KEYDOWN and event.key == K_ESCAPE:
                    return "OPTIONS"
                if event.type == MOUSEBUTTONDOWN and event.button == 1:
                    click = True
            self.screen.blit(self.assets["menu_background"], (0, 0))
            title = pygame.font.SysFont("Verdana", 28).render("Top 10 Scores", True, (255, 255, 255))
            self.screen.blit(title, (SCORES_SIZE[0] // 2 - title.get_width() // 2, 30))
            scores = self.score_manager.top_scores(10)
            padded_scores = scores + [None] * (10 - len(scores))
            rows_per_column = 5
            column_width = 280
            row_height = 60
            start_x = 50
            start_y = 90
            gap_x = 40
            texture_primary = self.assets["button_primary"]
            texture_secondary = self.assets["button_secondary"]
            font_row = pygame.font.SysFont("Verdana", 18)
            for idx, value in enumerate(padded_scores):
                column = idx // rows_per_column
                row = idx % rows_per_column
                x = start_x + column * (column_width + gap_x)
                y = start_y + row * (row_height + 10)
                rect = pygame.Rect(x, y, column_width, row_height)
                texture = texture_primary if idx % 2 == 0 else texture_secondary
                scaled = pygame.transform.smoothscale(texture, (rect.width, rect.height))
                self.screen.blit(scaled, rect)
                if value is None:
                    label = "—"
                else:
                    name, score = value
                    label = f"{idx + 1:02d}. {name[:14]}"
                    score_label = f"{score}"
                    name_surface = font_row.render(label, True, (20, 20, 20))
                    score_surface = font_row.render(score_label, True, (20, 20, 20))
                    self.screen.blit(name_surface, (rect.x + 12, rect.y + 8))
                    self.screen.blit(score_surface, (rect.right - score_surface.get_width() - 12, rect.y + rect.height - score_surface.get_height() - 8))
                    continue
                placeholder_surface = font_row.render(label, True, (80, 80, 80))
                self.screen.blit(placeholder_surface, (rect.x + 12, rect.y + 15))
            back_rect = pygame.Rect(SCORES_SIZE[0] - 170, SCORES_SIZE[1] - 80, 120, 50)
            back_texture = pygame.transform.smoothscale(self.assets["button_secondary"], (back_rect.width, back_rect.height))
            self.screen.blit(back_texture, back_rect)
            self._draw_text("Back", back_rect.x + 35, back_rect.y + 15)
            mx, my = pygame.mouse.get_pos()
            if back_rect.collidepoint((mx, my)) and click:
                return "OPTIONS"
            pygame.display.flip()
            self.clock.tick(FPS)

    def _draw_text(self, text: str, x: int, y: int, color: tuple[int, int, int] = (255, 255, 255)) -> None:
        surface = self.font.render(text, True, color)
        self.screen.blit(surface, (x, y))


if __name__ == "__main__":
    player_arg = sys.argv[1] if len(sys.argv) > 1 else "Player"
    GameApp(player_arg.strip()).run()



