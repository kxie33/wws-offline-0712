param([string]$OutputFile)
Add-Type -AssemblyName System.Drawing
$bitmap=[Drawing.Bitmap]::new(448,684)
$canvas=[Drawing.Graphics]::FromImage($bitmap)
$canvas.TextRenderingHint=[Drawing.Text.TextRenderingHint]::AntiAliasGridFit
function Draw-PanelBox($x,$y,$width,$height,$hex) {
    $brush=[Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml($hex))
    $canvas.FillRectangle($brush,$x,$y,$width,$height)
    $brush.Dispose()
}
function Draw-PanelText($label,$x,$y,$size,$hex) {
    $font=[Drawing.Font]::new('Microsoft YaHei UI',$size,[Drawing.FontStyle]::Regular,[Drawing.GraphicsUnit]::Pixel)
    $brush=[Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml($hex))
    $canvas.DrawString($label,$font,$brush,[single]$x,[single]$y)
    $brush.Dispose()
    $font.Dispose()
}
Draw-PanelBox 0 0 448 684 '#0B1B2A'
Draw-PanelBox 0 0 448 4 '#47DABF'
Draw-PanelText '战斗辅助' 20 15 25 '#F4FFFF'
Draw-PanelText 'OFFLINE    /    01' 138 26 12 '#7BBACB'
Draw-PanelText 'Alt + J    收起' 326 23 14 '#6AF1D4'
Draw-PanelBox 19 58 410 36 '#132D40'
$names=@('恢复全部生命值','无敌模式','修复部件、灭火与排水','全武器装填时间 −90%','立即完成全部装填','补满航母机库','飞机整备时间 −90%','无限消耗品 · 无冷却','主炮散布 −90%','主炮转速 +300%','关闭全部持续修改','跨战斗保持设置','快捷键提示')
$keys=@('1','2','3','4','5','6','7','8','9','−','0','P','H')
for($i=0;$i -lt $names.Count;$i++){
    $y=108+$i*38
    if($i -ge 10){$y+=46}
    Draw-PanelBox 19 $y 410 34 '#142D40'
    Draw-PanelText ("Alt + "+$keys[$i]) 27 ($y+7) 14 '#73EAD4'
    Draw-PanelText $names[$i] 109 ($y+5) 16 '#ECF7FF'
    if($i -in 0,2,4,5,10){Draw-PanelText '执行' 359 ($y+6) 14 '#F5C575'}
}
Draw-PanelText '设置与重置' 20 497 15 '#81A9C0'
Draw-PanelText '按住 Ctrl 点击选项，或直接使用组合键' 20 654 13 '#97B9C9'
$bitmap.Save($OutputFile,[Drawing.Imaging.ImageFormat]::Png)
$canvas.Dispose()
$bitmap.Dispose()
