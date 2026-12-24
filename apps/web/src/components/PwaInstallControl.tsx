import { useEffect, useState } from "react";
import { Download, MoreVertical, Share, Smartphone, WifiOff } from "lucide-react";
import { useI18n } from "../i18n";
import { Modal, Spinner } from "./ui";
import { isIosDevice, isStandaloneMode, type BeforeInstallPromptEvent } from "../lib/pwa";

export function OfflineBadge() {
  const { t } = useI18n();
  return (
    <span className="offline-badge" role="status" aria-live="polite">
      <WifiOff size={14} aria-hidden="true" />
      <span>{t("pwaOffline")}</span>
    </span>
  );
}

export default function PwaInstallControl() {
  const { t } = useI18n();
  const [standalone, setStandalone] = useState<boolean>(() => isStandaloneMode());
  const [installed, setInstalled] = useState(false);
  const [promptEvent, setPromptEvent] = useState<BeforeInstallPromptEvent | null>(null);
  const [showInstructions, setShowInstructions] = useState(false);
  const [installing, setInstalling] = useState(false);

  useEffect(() => {
    setStandalone(isStandaloneMode());
    const onPrompt = (event: Event) => {
      event.preventDefault();
      setPromptEvent(event as BeforeInstallPromptEvent);
    };
    const onInstalled = () => {
      setInstalled(true);
      setPromptEvent(null);
      setShowInstructions(false);
    };
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  if (standalone || installed) return null;

  const handleInstall = async () => {
    if (installing) return;
    if (!promptEvent) {
      setShowInstructions(true);
      return;
    }
    setInstalling(true);
    try {
      await promptEvent.prompt();
      const choice = await promptEvent.userChoice;
      setPromptEvent(null);
      if (choice && choice.outcome === "accepted") {
        setInstalled(true);
        setShowInstructions(false);
      }
    } catch {
      setPromptEvent(null);
      setShowInstructions(true);
    } finally {
      setInstalling(false);
    }
  };

  const ios = isIosDevice();

  return (
    <>
      <button
        type="button"
        className="btn btn-ghost btn-sm install-app-btn"
        onClick={() => { void handleInstall(); }}
        disabled={installing}
        aria-label={t("pwaInstall")}
        title={t("pwaInstall")}
      >
        {installing ? <Spinner /> : <Download size={15} aria-hidden="true" />}
        <span className="install-app-label">{t("pwaInstall")}</span>
      </button>
      <Modal
        open={showInstructions}
        title={t("pwaInstallTitle")}
        onClose={() => setShowInstructions(false)}
        maxWidth={520}
      >
        <div className="pwa-instructions">
          <p className="pwa-store-note" role="note">{t("pwaInstallNote")}</p>
          {ios ? (
            <section className="pwa-instruction-card" aria-labelledby="pwa-ios-title">
              <h3 id="pwa-ios-title"><Share size={16} aria-hidden="true" /> {t("pwaInstallIosTitle")}</h3>
              <p>{t("pwaInstallIosSteps")}</p>
            </section>
          ) : (
            <section className="pwa-instruction-card" aria-labelledby="pwa-android-title">
              <h3 id="pwa-android-title"><Smartphone size={16} aria-hidden="true" /> {t("pwaInstallAndroidTitle")}</h3>
              <p><MoreVertical size={14} aria-hidden="true" /> {t("pwaInstallAndroidSteps")}</p>
            </section>
          )}
          <section className="pwa-instruction-card" aria-labelledby="pwa-desktop-title">
            <h3 id="pwa-desktop-title"><Download size={16} aria-hidden="true" /> {t("pwaInstallDesktopTitle")}</h3>
            <p>{t("pwaInstallDesktopSteps")}</p>
          </section>
          <div className="import-actions">
            <button type="button" className="btn" onClick={() => setShowInstructions(false)} data-autofocus>
              {t("pwaCloseInstructions")}
            </button>
          </div>
        </div>
      </Modal>
    </>
  );
}
