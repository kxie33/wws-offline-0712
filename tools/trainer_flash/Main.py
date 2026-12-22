API_VERSION = 'API_v1.0'
MOD_NAME = 'OfflineTrainer'


def _quit(*args):
    flash.call('trainer.state', [False,0,'','',0,0,False])


events.onBattleQuit(_quit)
