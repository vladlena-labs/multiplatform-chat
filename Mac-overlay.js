// Run on macOS through the included .command launcher.
ObjC.import('AppKit');
ObjC.import('WebKit');
let panel,web,statusItem,controller,corner=3,screenIndex=0;
const defaults=$.NSUserDefaults.standardUserDefaults;
let zoom=Number(defaults.doubleForKey('MultiChatOverlayScale'))||1;
let sound=!defaults.boolForKey('MultiChatOverlayMuted'),hidden=false;
corner=Number(defaults.integerForKey('MultiChatOverlayCornerPlusOne')||4)-1;
function positionPanel() {
 const screens=$.NSScreen.screens;
 const frame=screens.objectAtIndex(screenIndex % screens.count).visibleFrame;
 panel.setFrameDisplay(frame,true);
 web.pageZoom=zoom;

}
function run(argv) {
 const app=$.NSApplication.sharedApplication;
 app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);
 panel=$.NSPanel.alloc.initWithContentRectStyleMaskBackingDefer($.NSMakeRect(0,0,390,520),$.NSWindowStyleMaskNonactivatingPanel,$.NSBackingStoreBuffered,false);
 panel.opaque=false;panel.backgroundColor=$.NSColor.clearColor;
 panel.hasShadow=false;panel.hidesOnDeactivate=false;panel.ignoresMouseEvents=true;
 panel.level=$.NSScreenSaverWindowLevel;
 panel.collectionBehavior=Number($.NSWindowCollectionBehaviorCanJoinAllSpaces)|Number($.NSWindowCollectionBehaviorFullScreenAuxiliary);
 ObjC.registerSubclass({name:'MultiChatRewardSound',superclass:'NSObject',methods:{
 'userContentController:didReceiveScriptMessage:':{types:['void',['id','id']],implementation:function(){if(sound)$.NSSound.soundNamed('Glass').play}}
 }});
 const cfg=$.WKWebViewConfiguration.alloc.init;
 const bridge=$.MultiChatRewardSound.alloc.init;
 cfg.userContentController.addScriptMessageHandlerName(bridge,'multichatSound');
 const boot='window.initialSound=true;window.initialCorner='+corner+';'+
  "window.addEventListener('hashchange',()=>{const c=location.hash.slice(1);if(/^[0-3]$/.test(c)&&window.layout)window.layout(Number(c),true)})";
 cfg.userContentController.addUserScript($.WKUserScript.alloc.initWithSourceInjectionTimeForMainFrameOnly(boot,0,true));
 web=$.WKWebView.alloc.initWithFrameConfiguration($.NSMakeRect(0,0,390,520),cfg);
 web.setValueForKey($.NSNumber.numberWithBool(false),'drawsBackground');
 web.autoresizingMask=Number($.NSViewWidthSizable)|Number($.NSViewHeightSizable);
 panel.contentView=web;
 const file=$.NSURL.URLWithString("http://127.0.0.1:18745/desktop");
 web.loadRequest($.NSURLRequest.requestWithURL(file));
 positionPanel();panel.orderFrontRegardless;
 ObjC.registerSubclass({name:'MultiChatChatPanelMenu',superclass:'NSObject',methods:{
  'chooseCorner:':{types:['void',['id']],implementation:function(item){corner=Number(item.tag);defaults.setIntegerForKey(corner+1,'MultiChatOverlayCornerPlusOne');const url=$.NSURL.URLWithString(ObjC.unwrap(file.absoluteString)+'#'+corner);web.loadRequest($.NSURLRequest.requestWithURL(url))}},
  'settings:':{types:['void',['id']],implementation:function(){$.NSWorkspace.sharedWorkspace.openURL($.NSURL.URLWithString("http://127.0.0.1:18745/settings"))}},
  'interact:':{types:['void',['id']],implementation:function(item){panel.ignoresMouseEvents=!panel.ignoresMouseEvents;item.state=panel.ignoresMouseEvents?0:1}},
  'resize:':{types:['void',['id']],implementation:function(item){zoom=Number(item.tag)/100;defaults.setDoubleForKey(zoom,'MultiChatOverlayScale');positionPanel()}},
  'sound:':{types:['void',['id']],implementation:function(item){sound=!sound;item.state=sound?1:0;defaults.setBoolForKey(!sound,'MultiChatOverlayMuted');positionPanel()}},
  'restore:':{types:['void',['id']],implementation:function(){if(!hidden){positionPanel();panel.orderFrontRegardless}}},
  'nextScreen:':{types:['void',['id']],implementation:function(){screenIndex++;positionPanel()}},
  'toggleChat:':{types:['void',['id']],implementation:function(){hidden=!hidden;if(hidden)panel.orderOut(null);else panel.orderFrontRegardless}},
  'quitChat:':{types:['void',['id']],implementation:function(){app.terminate(null)}}
 }});
 controller=$.MultiChatChatPanelMenu.alloc.init;
 statusItem=$.NSStatusBar.systemStatusBar.statusItemWithLength($.NSVariableStatusItemLength);
 statusItem.button.title='🌐';
 const menu=$.NSMenu.alloc.initWithTitle('Multiplatform Chat');
 function add(name,sel,tag){const i=$.NSMenuItem.alloc.initWithTitleActionKeyEquivalent(name,sel,'');i.target=controller;i.tag=tag||0;menu.addItem(i);return i}
 add('Переводчик / Translator','settings:');add('Мышь для меню сообщений','interact:');
 ['Сверху слева','Сверху справа','Снизу слева','Снизу справа'].forEach((s,i)=>add(s,'chooseCorner:',i));
 menu.addItem($.NSMenuItem.separatorItem);
 [65,80,100,125,150].forEach(n=>add('Размер '+n+' %','resize:',n));
 add('Звук выкупа','sound:').state=sound?1:0;
 const center=$.NSWorkspace.sharedWorkspace.notificationCenter;
 center.addObserverSelectorNameObject(controller,'restore:',$.NSWorkspaceActiveSpaceDidChangeNotification,null);
 center.addObserverSelectorNameObject(controller,'restore:',$.NSWorkspaceDidActivateApplicationNotification,null);
 $.NSNotificationCenter.defaultCenter.addObserverSelectorNameObject(controller,'restore:',$.NSApplicationDidChangeScreenParametersNotification,null);
 add('Следующий монитор','nextScreen:');add('Скрыть / показать','toggleChat:');add('Закрыть чат','quitChat:');
 statusItem.menu=menu;app.run;
}
