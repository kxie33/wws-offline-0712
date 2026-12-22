$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$voice=New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
 $voice.SelectVoice('Microsoft Huihui Desktop')
 $messages=@{start='防守纽波特海军基地。第一波敌舰正在接近。靠近基地内的维修船可以恢复耐久。';second='第二波敌舰接近，注意敌方驱逐舰。';third='第三波敌舰出现。守住防线，消灭所有来犯之敌。';romeo='友军巡洋舰罗密欧正在撤向基地，请掩护她摆脱追击。';assault='敌军发起三路总攻。注意中路旗舰。';failed='外围防御任务失败。敌军正在全面进攻。';breach='敌舰已突破防线，请立即回防。';repair='维修船已沉没。'}
 foreach($item in $messages.GetEnumerator()){
 $path=Join-Path (Resolve-Path server) ('newport_'+$item.Key+'.wav')
 $voice.SetOutputToWaveFile($path)
 $voice.Speak($item.Value)
 $voice.SetOutputToNull()
 }
}finally{$voice.Dispose()}
Get-ChildItem server/*.wav|Select-Object Name,Length