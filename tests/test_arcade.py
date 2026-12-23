import asyncio
from unittest.mock import MagicMock

import pygame
import pytest

import arcade
import screen.simulationScreen as simulationScreenModule
from screen.screenType import ScreenType
from screen.simulationScreen import SimulationScreen


@pytest.fixture
def reached(monkeypatch):
    milestones = []
    monkeypatch.setattr(simulationScreenModule.arcade, "reached", milestones.append)
    monkeypatch.setattr(pygame.display, "update", lambda *args: None)
    return milestones


def getScreen():
    config = MagicMock()
    config.limitTickSpeed = False
    config.localView = False
    config.endSimulationUponAllLivingEntitiesDying = True
    config.randomizeGridSizeUponRestart = False
    graphik = MagicMock()
    graphik.gameDisplay.get_size.return_value = (1280, 720)
    screen = SimulationScreen(graphik, config)
    screen.simulation = MagicMock()
    screen.simulation.numTicks = 0
    return screen


def runFrames(monkeypatch, screen, frames):
    left = [[] for _ in range(frames)]
    monkeypatch.setattr(pygame.event, "get",
                        lambda: left.pop(0) if left else [pygame.event.Event(pygame.QUIT)])
    return asyncio.run(screen.run())


def test_aHundredthTickIsAnnouncedAndNotBefore(monkeypatch, reached):
    screen = getScreen()
    screen.simulation.getNumLivingEntities.return_value = 3
    runFrames(monkeypatch, screen, 98)  # plus the quitting frame: 99 ticks
    assert reached == []
    screen.finishScreenChange()
    runFrames(monkeypatch, screen, 5)
    assert reached == ["ticks-100"]


def test_everythingDyingIsAnnounced(monkeypatch, reached):
    screen = getScreen()
    screen.simulation.getNumLivingEntities.return_value = 0
    assert runFrames(monkeypatch, screen, 1) == ScreenType.RESULTS_SCREEN
    assert reached == ["all-died"]


@pytest.mark.parametrize("key", [pygame.K_c, pygame.K_p, pygame.K_k,
                                 pygame.K_w, pygame.K_f, pygame.K_b])
def test_addingAnAnimalIsAnnounced(reached, key):
    screen = getScreen()
    screen.handleKeyDownEvent(pygame.K_h)
    assert reached == []
    screen.handleKeyDownEvent(key)
    assert reached == ["animal-added"]


def test_startingASimulationIsAnnounced(monkeypatch, reached):
    monkeypatch.setattr(simulationScreenModule, "Simulation", MagicMock())
    monkeypatch.setattr(pygame.display, "set_caption", lambda *args: None)
    screen = getScreen()
    assert reached == []
    screen.initializeSimulation()
    assert reached == ["sim-started"]


def test_theDesktopAnnouncesNothing(monkeypatch):
    monkeypatch.setattr(arcade.sys, "platform", "linux")
    arcade.reached("sim-started")


def test_theBrowserDispatchesOnThePageAndNeverRaises(monkeypatch):
    window = MagicMock()
    monkeypatch.setattr(arcade.sys, "platform", "emscripten")
    monkeypatch.setitem(arcade.sys.modules, "platform", MagicMock(window=window))
    arcade.reached("sim-started")
    window.eval.assert_called_once_with(
        'window.dispatchEvent(new CustomEvent("arcade:reached", {detail: "sim-started"}))')
    window.eval.side_effect = RuntimeError("no page")
    arcade.reached("sim-started")
