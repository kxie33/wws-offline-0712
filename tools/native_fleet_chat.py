"""Forward validated offline fleet lines to the native battle chat panel."""

AVATAR = """
_fleet_chat_parent = PlayerAvatar.onChatMessage
def _offline_fleet_chat(self,senderId,channelId,message,extraData):
    if senderId!=0 or channelId not in ('offline_fleet_team','offline_fleet_all'):
        return _fleet_chat_parent(self,senderId,channelId,message,extraData)
    if not message or not extraData:
        return
    channel = 'battle_team' if channelId=='offline_fleet_team' else 'battle_common'
    onBattleChatMessage(0,extraData,message,channel,None)
PlayerAvatar.onChatMessage = _offline_fleet_chat
"""
