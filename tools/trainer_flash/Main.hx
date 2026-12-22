import flash.display.Bitmap;
import flash.display.BitmapData;
import flash.display.Sprite;
import flash.events.MouseEvent;
import flash.text.TextField;
import flash.text.TextFormat;
import lesta.api.ModBase;

@:bitmap("dist/Combat-v8/offline_trainer.png")
class TrainerBackground extends BitmapData {}

@:keep
class Main extends ModBase {
    var panel:Sprite;
    var lastPress:Float = 0;

    public function new() { super(); }

    override public function init():Void {
        super.init();
        gameAPI.data.addCallBack("trainer.state", receive);
    }

    override public function fini():Void {
        clear();
        gameAPI.data.removeCallBack("trainer.state", receive);
        super.fini();
    }

    function clear():Void {
        if (panel == null) return;
        panel.removeEventListener(MouseEvent.CLICK, click);
        gameAPI.stage.removeChild(panel);
        panel = null;
    }

    function click(e:MouseEvent):Void {
        if (panel == null || !panel.mouseEnabled) return;
        var y:Float = panel.mouseY;
        for (i in 0...13) {
            var delta = y - (125 + 38*i + (i>=10 ? 46 : 0));
            if (delta > -17 && delta < 17) {
                var id = i < 10 ? i+1 : (i==10 ? 0 : i+3);
                gameAPI.data.call("trainer.press",[id]);
                break;
            }
        }
        e.stopPropagation();
    }

    function label(text:String,x:Int,y:Int,w:Int,color:UInt):Void {
        var tf = new TextField();
        tf.defaultTextFormat = new TextFormat("_sans",15,color,true);
        tf.text = text;
        tf.width = w;
        tf.height = 25;
        tf.x = x;
        tf.y = y;
        tf.mouseEnabled = tf.selectable = false;
        panel.addChild(tf);
    }

    function receive(show:Bool, mask:Int, hp:String, ship:String, w:Int, h:Int, pointer:Bool):Void {
        if (!show) { clear(); return; }
        var first = panel==null;
        if (first) {
            panel = new Sprite();
            panel.addChild(new Bitmap(new TrainerBackground(448,684)));
            panel.mouseChildren = false;
            panel.addEventListener(MouseEvent.CLICK,click);
            gameAPI.stage.addChild(panel);
        }
        panel.mouseEnabled = pointer;
        var scale = h<740 ? h/740.0 : 1.0;
        panel.scaleX = panel.scaleY = scale;
        panel.x = (w-448*scale)*0.5;
        panel.y = (h-684*scale)*0.5;
        while (panel.numChildren>1) panel.removeChildAt(panel.numChildren-1);
        label(hp,24,65,210,0x60f4cd);
        label(ship,235,65,187,0xc3dbe8);
        for (i in 0...13) {
            if (i==0 || i==2 || i==4 || i==5 || i==10) continue;
            var flag = i<10 ? i+1 : i;
            var on = (mask & (1<<flag))!=0;
            label(on ? "ON" : "OFF",362,113+38*i+(i>=10 ? 46 : 0),60,on ? 0x60f4cd : 0xb4c8db);
        }
        if (first) gameAPI.data.call("trainer.shown",[1]);
    }
}