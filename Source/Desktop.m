#import <AppKit/AppKit.h>

// Stable keys are the only arguments passed to Terminal.
static NSArray *keys(void) {
    return @[@"inspect",@"clean",@"install",@"network",@"accounts",@"work",@"backup"];
}
static NSArray *titles(void) {
    return @[@"环境检查",@"清理与备份",@"安装与共享项目",@"网络设置与验收",@"账号与规则",@"进入工作",@"导出与恢复"];
}
static NSArray *summaries(void) {
    return @[@"查看这台 Mac 的芯片、运行依赖、Claude 配置和 Cage 安装状态。",@"审计 Mac 默认 Claude 配置，校验备份后核对清理清单，或撤销一次已执行的清理。",@"安装或识别 Claude-Cage，并选择允许客机读写的项目文件夹。",@"用 CCMonitor 查看 Mac 本机网络，或在 Cage 客机验收断网。也可导入 Net.Coffee 规则并设置账号出口。",@"管理 Claude 登录与账号出口，为指定账号共享规则或 Skills。",@"打开 Cage 工作台或项目。使用 T3 前先验证选定线程能访问目标客机。",@"选择规则及 Skills，检查备份内容，然后恢复到新目录或指定配置目录。"];
}
static NSArray *actions(void) {
    return @[@"查看本机状态",@"审计与备份…",@"设置 Cage…",@"配置与验证…",@"管理账号…",@"选择工作入口…",@"打开备份向导…"];
}
static NSURL *routeURL(NSInteger i) {
    return [[NSBundle mainBundle] URLForResource:keys()[i] withExtension:@"command" subdirectory:@"actions"];
}
@interface Controller : NSObject <NSApplicationDelegate>
@property(strong) NSWindow *window;
@property(strong) NSMutableArray<NSButton*> *nav;
@property(strong) NSTextField *heading, *body, *detail;
@property(strong) NSButton *action;
@property NSInteger index;
@property BOOL smoke;
@end
static NSTextField *label(NSString *text, CGFloat size, BOOL bold) {
    NSTextField *v = [NSTextField wrappingLabelWithString:text];
    v.font = bold ? [NSFont boldSystemFontOfSize:size] : [NSFont systemFontOfSize:size];
    v.editable = NO;
    return v;
}
@implementation Controller
- (void)select:(NSButton*)sender {
    self.index = sender.tag;
    for (NSButton *b in self.nav) b.state = b.tag == self.index ? NSControlStateValueOn : NSControlStateValueOff;
    self.heading.stringValue = titles()[self.index];
    self.body.stringValue = summaries()[self.index];
    self.action.title = actions()[self.index];
    self.detail.stringValue = self.index == 0 ? @"只读检查，结果显示在本窗口" : (self.index == 5) ? @"默认工作入口为 Cage" : @"详细步骤将在 Mac 终端中打开";
}
- (void)launch:(id)sender {
    if (self.index == 0) {
        NSURL *script = [[NSBundle mainBundle] URLForResource:@"Start" withExtension:@"command" subdirectory:@"tools"];
        if (!script) { self.detail.stringValue=@"缺少环境检查组件。"; return; }
        self.detail.stringValue=@"正在检查本机…";
        self.action.enabled = NO;
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0), ^{
            NSTask *task = [NSTask new]; task.executableURL = [NSURL fileURLWithPath:@"/bin/bash"];
            task.arguments = @[script.path, @"inspect"]; task.standardInput = [NSFileHandle fileHandleWithNullDevice];
            NSPipe *output = [NSPipe pipe]; task.standardOutput=output; task.standardError=output;
            NSError *error=nil;
            BOOL started = [task launchAndReturnError:&error];
            NSString *report = error.localizedDescription;
            if (started) {
                NSData *data=[output.fileHandleForReading readDataToEndOfFile]; [task waitUntilExit];
                report=[[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
            }
            int status = started ? task.terminationStatus : -1;
            dispatch_async(dispatch_get_main_queue(), ^{
                self.action.enabled = YES;
                self.detail.stringValue = status == 0 ? @"本机检查完成" : @"本机检查需要处理";
                NSAlert *alert=[NSAlert new]; alert.messageText = status == 0 ? @"本机环境" : (status == 69 ? @"需要准备 Python 运行环境" : @"本机检查未完成");
                alert.informativeText=report.length ? report : @"没有返回检查结果。";
                if (status == 69) {
                    [alert addButtonWithTitle:@"打开运行环境向导…"];
                    [alert addButtonWithTitle:@"关闭"];
                    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse choice) {
                        if (choice == NSAlertFirstButtonReturn) {
                            NSURL *url=routeURL(0);
                            if(url) [self openTerminal:url];
                        }
                    }];
                } else {
                    [alert addButtonWithTitle:@"关闭"];
                    [alert beginSheetModalForWindow:self.window completionHandler:nil];
                }
            });
        });
        return;
    }
    self.detail.stringValue=@"正在打开终端…";
    NSURL *url = routeURL(self.index);
    if (!url) { NSBeep(); self.detail.stringValue = @"安装包缺少此入口，请重新解压。"; return; }
    [self openTerminal:url];
}
- (void)openTerminal:(NSURL *)url {
    NSWorkspace *ws = NSWorkspace.sharedWorkspace;
    NSURL *terminal = [ws URLForApplicationWithBundleIdentifier:@"com.apple.Terminal"];
    if (!terminal) { self.detail.stringValue = @"系统未找到终端。可使用包内 Start.command。"; return; }
    [ws openURLs:@[url] withApplicationAtURL:terminal configuration:[NSWorkspaceOpenConfiguration configuration] completionHandler:^(NSRunningApplication *app, NSError *err) {
        dispatch_async(dispatch_get_main_queue(), ^{ self.detail.stringValue = err ? err.localizedDescription : @"已打开终端，请在终端窗口继续。"; });
    }];
}
- (void)applicationDidFinishLaunching:(NSNotification *)note {
    NSWindow *w = [[NSWindow alloc] initWithContentRect:NSMakeRect(0,0,732,434) styleMask:(NSWindowStyleMaskTitled|NSWindowStyleMaskClosable|NSWindowStyleMaskMiniaturizable) backing:NSBackingStoreBuffered defer:NO];
    self.window=w; w.title=[NSString stringWithFormat:@"Red Magic 统一启动器 %@",[NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"]]; [w center]; w.releasedWhenClosed=NO;
    NSView *v=w.contentView;
    NSView *side=[[NSView alloc] initWithFrame:NSMakeRect(0,0,225,434)];
    side.appearance=[NSAppearance appearanceNamed:NSAppearanceNameDarkAqua]; side.wantsLayer=YES; side.layer.backgroundColor=[NSColor colorWithSRGBRed:0.12 green:0.10 blue:0.13 alpha:1].CGColor;
    [v addSubview:side];
    NSTextField *brand=label(@"Red Magic",27,YES); brand.textColor=NSColor.whiteColor; brand.frame=NSMakeRect(21,367,190,43); [side addSubview:brand];
    self.nav=[NSMutableArray array];
    for (NSInteger i=0;i<7;i++) {
        NSButton *b=[NSButton buttonWithTitle:titles()[i] target:self action:@selector(select:)];
        b.tag=i; b.frame=NSMakeRect(18,325-44*i,190,36); [b setButtonType:NSButtonTypePushOnPushOff];
        b.bezelStyle=NSBezelStyleRounded;
        NSDictionary *attrs=@{NSForegroundColorAttributeName:NSColor.whiteColor,NSFontAttributeName:[NSFont systemFontOfSize:14 weight:NSFontWeightMedium]};
        b.attributedTitle=[[NSAttributedString alloc] initWithString:titles()[i] attributes:attrs];
        b.attributedAlternateTitle=b.attributedTitle; [side addSubview:b]; [self.nav addObject:b];
    }
    self.heading=label(@"",31,YES); self.heading.frame=NSMakeRect(260,290,440,62); [v addSubview:self.heading];
    self.body=label(@"",16,NO); self.body.frame=NSMakeRect(262,170,414,100); [v addSubview:self.body];
    self.action=[NSButton buttonWithTitle:@"" target:self action:@selector(launch:)];
    self.action.frame=NSMakeRect(255,108,210,42); self.action.keyEquivalent=@"\r"; [v addSubview:self.action];
    self.detail=label(@"",13,NO); self.detail.textColor=NSColor.secondaryLabelColor; self.detail.frame=NSMakeRect(264,40,435,54); [v addSubview:self.detail];
    [self select:self.nav[0]];
    [w makeKeyAndOrderFront:nil]; [NSApp activateIgnoringOtherApps:YES];
    if (self.smoke) {
        for (NSButton *b in self.nav) {
            [self select:b];
            if (self.heading.stringValue.length == 0 || ![self.action.title isEqualToString:actions()[b.tag]] || !routeURL(b.tag)) exit(3);
        }
        printf("Window constructed, seven controls selected and resolved.\n");
        [NSApp terminate:nil];
    }
}
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication*)app { return YES; }
@end
int main(int argc,const char **argv) {
    @autoreleasepool {
        if (argc>1 && !strcmp(argv[1],"--check-bundle")) {
            for (int i=0;i<7;i++) {
                NSURL *url=routeURL(i);
                if (!url || ![NSFileManager.defaultManager isExecutableFileAtPath:url.path]) return 2;
            }
            puts("Seven executable bundle actions verified."); return 0;
        }
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        Controller *ctl=[Controller new]; NSApp.delegate=ctl; ctl.smoke=argc>1&&!strcmp(argv[1],"--smoke-window");
        NSMenu *menu=[NSMenu new]; NSMenuItem *item=[NSMenuItem new]; [menu addItem:item]; NSMenu *appMenu=[NSMenu new]; item.submenu=appMenu;
        [appMenu addItemWithTitle:@"退出 Red Magic" action:@selector(terminate:) keyEquivalent:@"q"]; NSApp.mainMenu=menu;
        [NSApp run];
    }
    return 0;
}
