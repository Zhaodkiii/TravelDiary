import SwiftUI

@main
struct TravelDiaryApp: App {
    @UIApplicationDelegateAdaptor(RemotePushAppDelegateBridge.self) private var pushDelegate
    @Environment(\.scenePhase) private var scenePhase
    #if DEBUG
    @State private var paymentProbe: PrintProbeLink?
    #endif
    @State private var versionDecision: SupportBackend.VersionDecision?
    @State private var didCheckVersion = false
    @Environment(\.openURL) private var openURL
    @State private var container = AppContainer.live()

    var body: some Scene {
        WindowGroup {
            #if DEBUG
            if ProcessInfo.processInfo.arguments.contains("--preview-login") {
                LoginView(viewModel: container.contentDependencies.coordinator.makeLoginViewModel())
            } else if ProcessInfo.processInfo.arguments.contains("--preview-personal-center") {
                PersonalCenterPreview()
            } else if ProcessInfo.processInfo.arguments.contains("--preview-pro-subscription") {
                ProSubscriptionPreview()
            } else if ProcessInfo.processInfo.arguments.contains("--preview-pro-membership") {
                ProMembershipPreview()
            } else {
                applicationContent
            }
            #else
            applicationContent
            #endif
        }
    }

    private var applicationContent: some View {
            ContentView(dependencies: container.contentDependencies)
                .environment(\.managedObjectContext, container.coreDataStack.viewContext)
                .task {
                    guard !didCheckVersion else { return }
                    didCheckVersion = true
                    let channel = switch container.environment {
                    case .debug: "internal"
                    case .staging: "testflight"
                    case .production: "production"
                    }
                    guard let decision = try? await container.backend.checkVersion(channel: channel),
                          decision.hasUpdate, decision.appStoreLink != nil else { return }
                    versionDecision = decision
                    await container.backend.recordVersionAction(
                        decision.forceUpdate == true ? "force_update_shown" : "optional_update_shown",
                        checkLogId: decision.checkLogId
                    )
                }
                .overlay {
                    if let decision = versionDecision, let link = decision.appStoreLink {
                        ZStack {
                            Color.black.opacity(0.4).ignoresSafeArea()
                            VStack(spacing: 16) {
                                Text(decision.updateTitle ?? "发现新版本").font(.headline)
                                Text(decision.updateMessage ?? decision.releaseNotes ?? "请前往 App Store 更新。")
                                    .lineLimit(6)
                                Button("前往更新") {
                                    Task { await container.backend.recordVersionAction("update_clicked", checkLogId: decision.checkLogId) }
                                    openURL(link)
                                    if decision.forceUpdate != true { versionDecision = nil }
                                }.buttonStyle(.borderedProminent)
                                if decision.forceUpdate != true {
                                    Button("稍后再说") {
                                        Task { await container.backend.recordVersionAction("later_clicked", checkLogId: decision.checkLogId) }
                                        versionDecision = nil
                                    }
                                }
                            }
                            .padding(24).frame(maxWidth: 340).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 20))
                            .padding()
                        }.accessibilityAddTraits(.isModal)
                    }
                }
                .onOpenURL { url in
                    #if DEBUG
                    if let link = PrintProbeLink(url) { paymentProbe = link; return }
                    #endif
                    if !AlipayPrintPayment.shared.handle(url) { WeChatPrintPayment.shared.handle(url) }
                }
                .onReceive(NotificationCenter.default.publisher(for: .printPaymentReturned)) { note in
                    let outcome = (note.userInfo?["outcome"] as? String).flatMap(PrintPaymentReturn.init(rawValue:)) ?? .returned
                    PrintOrderService.shared.paymentReturned(outcome)
                }
                .onChange(of: scenePhase) { _, phase in
                    if phase == .active {
                        PrintOrderService.shared.resumePayments()
                        Task { await RegionRepository.shared.checkForUpdates() }
                    }
                }
                #if DEBUG
                .sheet(item: $paymentProbe) { PrintProbeScreen(link: $0) }
                #endif
                .onContinueUserActivity(NSUserActivityTypeBrowsingWeb) { WeChatPrintPayment.shared.handle($0) }
    }
}
