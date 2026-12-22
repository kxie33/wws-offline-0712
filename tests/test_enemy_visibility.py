import os
import unittest


class Vehicle(object):
    isPlayer = False
    isAlive = True
    uiEnabled = 0
    visible = True

    def startAppearing(self):
        self.visible = True

    def startDissapearing(self):
        self.visible = False

    def tryAppear(self):
        self.startAppearing()


execfile(os.path.join(os.path.dirname(__file__), '..', 'tools', 'offline_visibility.py'))


class VisibilityTest(unittest.TestCase):
    def test_retry_and_rediscovery(self):
        ship = Vehicle()
        for i in range(2):
            ship.startDissapearing()
            ship.tryAppear()
            self.assertFalse(ship.visible)
        ship.uiEnabled = 1
        ship.startAppearing()
        self.assertTrue(ship.visible)
        ship.startDissapearing()
        ship.tryAppear()
        self.assertTrue(ship.visible)

    def test_old_callback_after_second_loss(self):
        ship = Vehicle()
        ship.startDissapearing()
        callback = ship.tryAppear
        ship.uiEnabled = 1
        ship.startAppearing()
        ship.uiEnabled = 0
        ship.startDissapearing()
        callback()
        self.assertFalse(ship.visible)

    def test_player_wreck_and_initial_load(self):
        ship = Vehicle()
        ship.visible = False
        ship.startAppearing()
        self.assertTrue(ship.visible)
        ship.startDissapearing()
        ship.isAlive = False
        ship.tryAppear()
        self.assertTrue(ship.visible)
        own = Vehicle()
        own.isPlayer = True
        own.startDissapearing()
        own.tryAppear()
        self.assertTrue(own.visible)
