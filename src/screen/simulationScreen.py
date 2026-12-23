import asyncio
import os
import sys
import pygame

import arcade
from entity.chicken import Chicken
from entity.cow import Cow
from entity.fox import Fox
from entity.grass import Grass
from entity.livingEntity import LivingEntity
from entity.pig import Pig
from entity.rabbit import Rabbit
from entity.wolf import Wolf
from preponderous.graphik import Graphik
from screen.screenType import ScreenType
from simulation.config import Config
from simulation.simulation import Simulation
from ui.gameDisplayFactory import GameDisplayFactory
from ui.clickableGraphik import surfaceOffset
from ui.textAlertDrawTool import TextAlertDrawTool
from ui.textAlertFactory import TextAlertFactory

# the keys that add an animal to the simulation
ANIMAL_KEYS = (pygame.K_c, pygame.K_p, pygame.K_k, pygame.K_w, pygame.K_f, pygame.K_b)
# the tick at which a simulation has been watched for a while (arcade's "ticks-100")
WATCHED_TICKS = 100
# Under PAUSED: how to carry on, so a held simulation never looks stuck
PAUSED_HINT = "press Space or Esc to resume"
# PAUSED (50 points) and its hint (24 points, 45 pixels lower) are centred on the window; a
# location alert opened while paused keeps out of this much around them
PAUSED_HALF_WIDTH = 180
PAUSED_ABOVE = 32
PAUSED_BELOW = 45 + 16
ALERT_GAP = 8


# The (x, y, width, height) PAUSED and its hint take in a window this size.
def pausedArea(width, height):
    return (width / 2 - PAUSED_HALF_WIDTH, height / 2 - PAUSED_ABOVE,
            2 * PAUSED_HALF_WIDTH, PAUSED_ABOVE + PAUSED_BELOW)


# Moves a location alert (drawn by TextAlertDrawTool: a background box from (x - size * 6,
# y - size), 20 pixels a line plus 20) below `area` (PAUSED's), or above it where there is no
# room below, when its box would cover it. Returns True when it moved.
def moveAlertClearOf(textAlert, area, windowHeight, backgroundWidth=250):
    ax, ay, aw, ah = area
    left, top = textAlert.x - textAlert.size * 6, textAlert.y - textAlert.size
    height = 20 * len(textAlert.text) + 20
    if left >= ax + aw or left + backgroundWidth <= ax or top >= ay + ah or top + height <= ay:
        return False
    below = ay + ah + ALERT_GAP
    above = ay - ALERT_GAP - height
    if below + height <= windowHeight:
        top = below
    elif above >= 0:
        top = above
    else:
        return False
    textAlert.y = top + textAlert.size
    return True

# @author Daniel McCoy Stephenson
class SimulationScreen:
    # constructors -----------------------------------------------------------
    def __init__(self, graphik: Graphik, config: Config):
        self.__graphik = graphik
        self.__config = config
        self.__nextScreen = ScreenType.RESULTS_SCREEN
        self.__changeScreen = False
        self.__paused = False
        self.__debug = False
        self.__textAlerts = []
        self.__textAlertFactory = TextAlertFactory()
        self.__textAlertDrawTool = TextAlertDrawTool()
        self.__gameDisplayFactory = GameDisplayFactory()
        self.__selectedEntity = None
        self.__recording = None
    
    # public methods ---------------------------------------------------------
    # Sets the UsdRecording that records each tick of the simulation (apex.py --record), or
    # None to record nothing, which is the default.
    def setRecording(self, recording):
        self.__recording = recording

    def getRecording(self):
        return self.__recording

    # The screen's state and actions, for the 3D window (strata_view), which runs the same rules
    # with its own event loop and drawing: the keys, the click on a location, the colours and the
    # readouts all come from here, so the two windows cannot drift apart.
    def isPaused(self):
        return self.__paused

    def setPaused(self, paused):
        self.__paused = paused

    def isDebugEnabled(self):
        return self.__debug

    def getSelectedEntity(self):
        return self.__selectedEntity

    def setSelectedEntity(self, entity):
        self.__selectedEntity = entity

    def getTextAlerts(self):
        return self.__textAlerts

    def getNextScreen(self):
        return self.__nextScreen

    def isChangingScreen(self):
        return self.__changeScreen

    def finishScreenChange(self):
        self.__changeScreen = False

    def requestScreen(self, screenType):
        self.__nextScreen = screenType
        self.__changeScreen = True

    def handleKeyDownEvent(self, key):
        self.__handleKeyDownEvent(key)

    # Shows a location's contents and selects its top living entity, as a click on it does.
    def selectLocation(self, location):
        self.__selectLocation(location)

    def getColorOfLocation(self, location):
        return self.__getColorOfLocation(location)

    def locationContainsLivingEntity(self, location):
        return self.__locationContainsLivingEntity(location)

    # Draws the statistics with this screen's graphik, or with `graphik` (the browser's 3D view
    # draws them into a recorder of its own while the 2D screen keeps drawing its board).
    def displayStats(self, graphik=None):
        self.__displayStats(graphik)

    def drawTextAlerts(self):
        self.__drawTextAlerts()

    # The window title: the simulation's name, its size and whether it is muted.
    def getCaption(self):
        caption = "Apex - " + self.simulation.name + " - " + str(self.simulation.environment.getGrid().getColumns()) + "x" + str(self.simulation.environment.getGrid().getRows())
        if self.__config.muted:
            caption += " (muted)"
        return caption

    # Shows the caption (M changes it). The 3D window overrides this.
    def applyCaption(self, caption):
        pygame.display.set_caption(caption)

    # Re-creates the display for Config.fullscreen (F11 flips it). The 3D window overrides this.
    def applyFullscreen(self):
        self.__initializeGameDisplay()

    # A press, before it is read as a click on a location: True when something else took it (the
    # browser game's on-screen keys, strata_view/web.py). Nothing does here.
    def handlePointerDown(self, position):
        return False

    # Whether the loop draws the board each step. The browser's 3D view turns this off while it
    # shows the board itself, as the 2D canvas is hidden then, and calls drawBoard() when the 2D
    # view comes back.
    def isDrawingBoard(self):
        return True

    # Draws the board as it is now (black once every living entity is gone), with the
    # statistics if they are on.
    def drawBoard(self):
        self.__graphik.gameDisplay.fill(self.__config.black)
        if self.simulation.getNumLivingEntities() != 0:
            if self.__config.localView and self.__selectedEntity != None:
                self.__drawAreaAroundSelectedEntity()
            else:
                self.__drawEnvironment()

            if self.__debug:
                self.__displayStats()

    # Invokes the simulation screen loop. Async so it can run in a browser (pygbag): every wait
    # in it is awaited rather than slept, so the page gets control back once a frame.
    async def run(self):
        while not self.__changeScreen:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.__nextScreen = ScreenType.NONE
                    self.__changeScreen = True
                    break
                elif event.type == pygame.KEYDOWN:
                    self.__handleKeyDownEvent(event.key)
                elif event.type == pygame.VIDEORESIZE:
                    self.simulation.initializeLocationWidthAndHeight()
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    if self.handlePointerDown(event.pos):
                        pass
                    elif self.__config.localView == False:
                        self.__handleMouseClickEvent(event.pos)
            
            if not self.__paused:
                self.simulation.update()
                if self.__recording is not None:
                    self.__recording.recordTick(self.simulation)
                if self.isDrawingBoard():
                    self.drawBoard()
            
            self.__drawTextAlerts()
            
            # if selected entity is no longer alive, deselect it
            if self.__selectedEntity != None and not self.simulation.environment.isEntityPresent(self.__selectedEntity):
                self.__selectedEntity = None
                
                # if local view, switch back to global view
                if self.__config.localView:
                    self.__config.localView = False

            self.__drawVersion()
            pygame.display.update()
            if (self.__config.limitTickSpeed):
                await asyncio.sleep((self.__config.maxTickSpeed - self.__config.tickSpeed)/self.__config.maxTickSpeed)
            else:
                await asyncio.sleep(0)
            
            if not self.__paused:
                self.simulation.numTicks += 1
                if self.simulation.numTicks == WATCHED_TICKS:
                    arcade.reached("ticks-100")
            
            if self.__paused:
                x, y = self.__graphik.gameDisplay.get_size()
                self.__graphik.drawText("PAUSED", x/2, y/2, 50, self.__config.black)
                self.__graphik.drawText(PAUSED_HINT, x/2, y/2 + 45, 24, self.__config.black)

            if (self.__config.endSimulationUponAllLivingEntitiesDying):
                if self.simulation.getNumLivingEntities() == 0:
                    await asyncio.sleep(1)
                    self.simulation.cleanup()
                    arcade.reached("all-died")
                    if self.__config.randomizeGridSizeUponRestart:
                        self.__config.randomizeGridSize()
                        self.__config.randomizeGrassGrowTime()
                        self.__config.calculateValues()
                    self.__nextScreen = ScreenType.RESULTS_SCREEN
                    self.__changeScreen = True
                    if self.__paused:
                        self.__paused = False

        self.__changeScreen = False
        return self.__nextScreen
    
    def initializeSimulation(self):
        name = "Simulation"
        self.simulation = Simulation(name, self.__config, self.__graphik.gameDisplay)
        self.simulation.generateInitialEntities()
        self.simulation.placeInitialEntitiesInEnvironment()
        self.simulation.environment.printInfo()
        self.__initializeCaption()
        arcade.reached("sim-started")

    # private methods --------------------------------------------------------
    # Re-creates the game display so that it matches the current fullscreen setting, and points
    # everything that holds a reference to the old surface at the new one. Called when F11 toggles
    # Config.fullscreen.
    def __initializeGameDisplay(self):
        gameDisplay = self.__gameDisplayFactory.createGameDisplay(self.__config)
        self.__graphik.gameDisplay = gameDisplay
        self.simulation.setGameDisplay(gameDisplay)
        self.simulation.initializeLocationWidthAndHeight()

    def __initializeCaption(self):
        self.applyCaption(self.getCaption())

    def __drawVersion(self):
        if os.path.isfile("version.txt"):
            with open("version.txt", "r") as file:
                version = file.read()

                # display centered at bottom of screen
                self.__graphik.drawText(
                    version,
                    self.__graphik.getGameDisplay().get_size()[0] / 2,
                    self.__graphik.getGameDisplay().get_size()[1] - 10,
                    16,
                    (255, 255, 255),
                )

    # Draws the environment that belongs to the simulation in its entirety.
    def __drawEnvironment(self):
        for locationId in self.simulation.environment.getGrid().getLocations():
            location = self.simulation.environment.getGrid().getLocations()[locationId]
            self.__drawLocation(location, location.getX() * self.simulation.locationWidth - 1, location.getY() * self.simulation.locationHeight - 1, self.simulation.locationWidth + 2, self.simulation.locationHeight + 2)

    # Draws a location at a specified position.
    def __drawLocation(self, location, xPos, yPos, width, height):
        color = self.__getColorOfLocation(location)
        self.__graphik.drawRectangle(xPos, yPos, width, height, color)
        if self.__config.eyesEnabled and location != -1 and self.__locationContainsLivingEntity(location):
            eyeSizeFactor = 0.25
            pupilSizeFactor = 0.5
            self.__drawEyes(xPos, yPos, width, height, eyeSizeFactor, pupilSizeFactor)

    # Returns the color that a location should be displayed as.
    def __getColorOfLocation(self, location):
        if location == -1:
            color = self.__config.black
        else:
            color = self.__config.brown
            if location.getNumEntities() > 0:
                topEntityId = list(location.getEntities().keys())[-1]
                topEntity = location.getEntities()[topEntityId]
                oldestLivingEntityId = self.simulation.livingEntityIds[0]
                oldestLivingEntity = self.simulation.entities[oldestLivingEntityId]
                if self.__config.highlightOldestEntity and topEntity.getID() == oldestLivingEntity.getID():
                    color = self.__config.highlightColor
                else:
                    color = topEntity.getColor()
        return color

    def __locationContainsLivingEntity(self, location):
        if location.getNumEntities() == 0:
            return False
        topEntityId = list(location.getEntities().keys())[-1]
        topEntity = location.getEntities()[topEntityId]
        return location.getNumEntities() > 0 and isinstance(topEntity, LivingEntity)

    def __drawEyes(self, xPos, yPos, width, height, eyeSizeFactor, pupilSizeFactor):
        # draw eyes
        leftEyeXPos = xPos + width/8
        leftEyeYPos = yPos + height/4
        leftEyeWidth = width*eyeSizeFactor
        leftEyeHeight = height*eyeSizeFactor
        self.__graphik.drawRectangle(leftEyeXPos, leftEyeYPos, leftEyeWidth, leftEyeHeight, self.__config.white)
        
        rightEyeXPos = xPos + width/2
        rightEyeYPos = yPos + height/4
        rightEyeWidth = width*eyeSizeFactor
        rightEyeHeight = height*eyeSizeFactor
        self.__graphik.drawRectangle(rightEyeXPos, rightEyeYPos, rightEyeWidth, rightEyeHeight, self.__config.white)
        
        # draw pupils            
        leftPupilXPos = leftEyeXPos + leftEyeWidth/4
        leftPupilYPos = leftEyeYPos + leftEyeHeight/4
        leftPupilWidth = leftEyeWidth*pupilSizeFactor
        leftPupilHeight = leftEyeHeight*pupilSizeFactor
        self.__graphik.drawRectangle(leftPupilXPos, leftPupilYPos, leftPupilWidth, leftPupilHeight, self.__config.black)
        
        rightPupilXPos = rightEyeXPos + rightEyeWidth/4
        rightPupilYPos = rightEyeYPos + rightEyeHeight/4
        rightPupilWidth = rightEyeWidth*pupilSizeFactor
        rightPupilHeight = rightEyeHeight*pupilSizeFactor
        self.__graphik.drawRectangle(rightPupilXPos, rightPupilYPos, rightPupilWidth, rightPupilHeight, self.__config.black)

    # Draws the immediate area around the selected entity.
    def __drawAreaAroundSelectedEntity(self):
        locationID = self.__selectedEntity.getLocationID()
        grid = self.simulation.environment.getGrid()
        location = grid.getLocation(locationID)
        x, y = self.__graphik.gameDisplay.get_size()
        width = x/(self.__config.localViewSize*2 + 1)
        height = y/(self.__config.localViewSize*2 + 1)
        xpos = width*self.__config.localViewSize
        ypos = height*self.__config.localViewSize
        yBackup = ypos
        self.__drawRow(location, grid, xpos, ypos, width, height)
        self.__drawRowsAboveLocation(location, grid, xpos, ypos, width, height)
        ypos = yBackup
        self.__drawRowsBelowLocation(location, grid, xpos, ypos, width, height)

    # Draws locations to the left of a given location.
    def __drawLocationsToTheLeftOfLocation(self, location, grid, xpos, ypos, width, height):
        tempLoc = location
        while tempLoc != -1:
            xpos = xpos - width
            ypos = ypos
            self.__drawLocation(grid.getLeft(tempLoc), xpos, ypos, width, height)
            tempLoc = grid.getLeft(tempLoc)
    
    # Draws locations to the right of a given location.
    def __drawLocationsToTheRightOfLocation(self, location, grid, xpos, ypos, width, height):
        tempLoc = location
        while tempLoc != -1:
            xpos = xpos + width
            ypos = ypos
            self.__drawLocation(grid.getRight(tempLoc), xpos, ypos, width, height)
            tempLoc = grid.getRight(tempLoc)
    
    # Draws a row of locations starting at a given location.
    def __drawRow(self, location, grid, xpos, ypos, width, height):
        self.__drawLocation(location, xpos, ypos, width, height)
        xBackup = xpos
        self.__drawLocationsToTheLeftOfLocation(location, grid, xpos, ypos, width, height)
        xpos = xBackup
        self.__drawLocationsToTheRightOfLocation(location, grid, xpos, ypos, width, height)
    
    # Draws rows of locations starting above a given location.
    def __drawRowsAboveLocation(self, location, grid, xpos, ypos, width, height):
        nextLocation = grid.getUp(location)
        while nextLocation != -1:
            ypos = ypos - height
            self.__drawRow(nextLocation, grid, xpos, ypos, width, height)
            nextLocation = grid.getUp(nextLocation)

    # Draws rows of locations starting below a given location.
    def __drawRowsBelowLocation(self, location, grid, xpos, ypos, width, height):
        nextLocation = grid.getDown(location)
        while nextLocation != -1:
            ypos = ypos + height
            self.__drawRow(nextLocation, grid, xpos, ypos, width, height)
            nextLocation = grid.getDown(nextLocation)

    def __drawTextAlerts(self):
        if self.__paused and self.__textAlerts:
            # a location opened while paused keeps clear of PAUSED and how to resume (on a phone
            # the board's middle, where a tap lands, is where they are drawn)
            width, height = self.__graphik.gameDisplay.get_size()
            area = pausedArea(width, height)
            moved = [moveAlertClearOf(textAlert, area, height) for textAlert in self.__textAlerts]
            if any(moved) and self.isDrawingBoard():
                self.drawBoard()  # no box is left behind where an alert was drawn before
        for textAlert in list(self.__textAlerts):
            self.__textAlertDrawTool.drawTextAlert(textAlert, self.__graphik)
            textAlert.duration -= 1
            if textAlert.duration == 0:
                self.__textAlerts.remove(textAlert)

    # Draws some statistics to the screen, which are updated each tick. This can be laggy.
    def __displayStats(self, graphik=None):
        graphik = self.__graphik if graphik is None else graphik
        startingX = 100
        startingY = 10
        text = []
        if self.__config.limitTickSpeed:
            self.__addStatToText(text, "Tick Speed:", str(self.__config.tickSpeed))
        self.__addStatToText(text, "Num Ticks:", str(self.simulation.numTicks))
        self.__addStatToText(text, "Entities:", str(len(self.simulation.entities)))
        self.__addStatToText(text, "Living Entities:", str(self.simulation.getNumLivingEntities()))
        self.__addStatToText(text, "Grass:", str(self.simulation.getNumberOfEntitiesOfType(Grass)))
        self.__addStatToText(text, "Excrement:", str(self.simulation.getNumExcrement()))
        self.__addStatToText(text, "Chickens:", str(self.simulation.getNumberOfLivingEntitiesOfType(Chicken)))
        self.__addStatToText(text, "Pigs:", str(self.simulation.getNumberOfLivingEntitiesOfType(Pig)))
        self.__addStatToText(text, "Cows:", str(self.simulation.getNumberOfLivingEntitiesOfType(Cow)))
        self.__addStatToText(text, "Wolves:", str(self.simulation.getNumberOfLivingEntitiesOfType(Wolf)))
        self.__addStatToText(text, "Foxes:", str(self.simulation.getNumberOfLivingEntitiesOfType(Fox)))
        self.__addStatToText(text, "Rabbits:", str(self.simulation.getNumberOfLivingEntitiesOfType(Rabbit)))

        buffer = self.__config.textSize

        for i in range(0, len(text)):
            graphik.drawText(text[i], startingX, startingY + buffer*i, self.__config.textSize, self.__config.black)

    def __addStatToText(self, text, key, value):
        text.append(key)
        text.append(value)
        text.append("")

    # Defines the controls of the application.
    def __handleKeyDownEvent(self, key):
        if key in ANIMAL_KEYS:
            arcade.reached("animal-added")
        if key == pygame.K_d:
            if self.__debug == True:
                self.__debug = False
            else:
                self.__debug = True
        if key == pygame.K_q:
            self.simulation.cleanup()
            # a browser tab has nothing to quit to, so there q ends the simulation instead
            if sys.platform == "emscripten":
                self.__nextScreen = ScreenType.RESULTS_SCREEN
            else:
                self.__nextScreen = ScreenType.NONE
            self.__changeScreen = True
        if key == pygame.K_r:
            self.simulation.cleanup()
            self.__nextScreen = ScreenType.SETUP_SCREEN
            self.__changeScreen = True
        if key == pygame.K_c:
            chicken = Chicken("player-created-chicken")
            self.simulation.environment.addEntity(chicken)
            self.simulation.addEntityToTrackedEntities(chicken)
        if key == pygame.K_p:
            pig = Pig("player-created-pig")
            self.simulation.environment.addEntity(pig)
            self.simulation.addEntityToTrackedEntities(pig)
        if key == pygame.K_k:
            cow = Cow("player-created-cow")
            self.simulation.environment.addEntity(cow)
            self.simulation.addEntityToTrackedEntities(cow)
        if key == pygame.K_w:
            wolf = Wolf("player-created-wolf")
            self.simulation.environment.addEntity(wolf)
            self.simulation.addEntityToTrackedEntities(wolf)
        if key == pygame.K_f:
            fox = Fox("player-created-fox")
            self.simulation.environment.addEntity(fox)
            self.simulation.addEntityToTrackedEntities(fox)
        if key == pygame.K_b:
            rabbit = Rabbit("player-created-rabbit")
            self.simulation.environment.addEntity(rabbit)
            self.simulation.addEntityToTrackedEntities(rabbit)
        if key == pygame.K_RIGHTBRACKET:
            if self.__config.tickSpeed < self.__config.maxTickSpeed:
                self.__config.tickSpeed += 1
        if key == pygame.K_LEFTBRACKET:
            if self.__config.tickSpeed > 1:
                self.__config.tickSpeed -= 1
        if key == pygame.K_l:
            if self.__config.limitTickSpeed:
                self.__config.limitTickSpeed = False
            else:
                self.__config.limitTickSpeed = True
        if key == pygame.K_SPACE or key == pygame.K_ESCAPE:
            if self.__paused:
                self.__paused = False
            else:
                self.__paused = True
        if key == pygame.K_v:
            if self.__config.localView:
                self.__config.localView = False
            else:
                self.__config.localView = True
        if key == pygame.K_h:
            if self.__config.highlightOldestEntity:
                self.__config.highlightOldestEntity = False
            else:
                self.__config.highlightOldestEntity = True
        if key == pygame.K_UP:
            if self.__config.localViewSize < self.__config.maxLocalViewSize:
                self.__config.localViewSize += 1
        if key == pygame.K_DOWN:
            if self.__config.localViewSize > 1:
                self.__config.localViewSize -= 1
        if key == pygame.K_F11:
            if self.__config.fullscreen:
                self.__config.fullscreen = False
            else:
                self.__config.fullscreen = True
            self.applyFullscreen()
        if key == pygame.K_m:
            if self.__config.muted:
                self.__config.muted = False
            else:
                self.__config.muted = True
            self.__initializeCaption()
        if key == pygame.K_e:
            if self.__config.eyesEnabled:
                self.__config.eyesEnabled = False
            else:
                self.__config.eyesEnabled = True

    def __retrieveLocationAtMousePosition(self, pos):
        x, y = pos
        grid = self.simulation.environment.getGrid()
        locationWidth = self.simulation.locationWidth
        locationHeight = self.simulation.locationHeight
        locationX = x // locationWidth
        locationY = y // locationHeight
        location = grid.getLocationByCoordinates(locationX, locationY)
        return location
                
    def __handleMouseClickEvent(self, pos):
        # in the board's pixels: the browser's 2D canvas on a phone draws it below the window's top
        left, top = surfaceOffset(self.__graphik.gameDisplay)
        location = self.__retrieveLocationAtMousePosition((pos[0] - left, pos[1] - top))
        self.__selectLocation(location)
        if location != -1:
            pygame.display.update()

    def __selectLocation(self, location):
        if location != -1:
            self.__printLocationInfoToConsole(location)
            self.__createTextAlertForLocationInfo(location)
            if location.getNumEntities() > 0:
                topEntity = location.getEntities()[list(location.getEntities().keys())[-1]]
                if isinstance(topEntity, LivingEntity):
                    self.__selectedEntity = topEntity
                else:
                    self.__selectedEntity = None

    def __createTextAlertForLocationInfo(self, location):
        newAlert = self.__textAlertFactory.createTextAlertForLocationInfo(location, self.simulation, self.__config)
        self.__textAlerts.append(newAlert)

    def __printLocationInfoToConsole(self, location):
        if location != -1:
            print("")
            print("=== Location (" + str(location.getX()) + ", " + str(location.getY()) + ") ===")
            print("Number of entities: " + str(location.getNumEntities()))
            entityNames = []
            for entityId in location.getEntities():
                entity = location.getEntities()[entityId]
                entityNames.append(entity.getName())
            # print occurrences
            for entityName in set(entityNames):
                print(entityName + ": " + str(entityNames.count(entityName)))
            print("")