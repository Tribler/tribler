import SaveButton from "./SaveButton";
import toast from "react-hot-toast";
import {Checkbox} from "@/components/ui/checkbox";
import {Slider} from "@/components/ui/slider";
import {Settings} from "@/models/settings.model";
import {triblerService} from "@/services/tribler.service";
import {isErrorDict} from "@/services/reporting";
import {useEffect, useState} from "react";
import {useTranslation} from "react-i18next";

export default function Anonimity() {
    const {t} = useTranslation();
    const [settings, setSettings] = useState<Settings>();

    useEffect(() => {
        (async () => {
            const response = await triblerService.getSettings();
            if (response === undefined) {
                toast.error(`${t("ToastErrorGetSettings")} ${t("ToastErrorGenNetworkErr")}`);
            } else if (isErrorDict(response)) {
                toast.error(`${t("ToastErrorGetSettings")} ${response.error.message}`);
            } else {
                setSettings(response);
            }
        })();
    }, []);

    function hopsToString(hops: number | undefined) {
        switch (hops) {
            case 3: {
                return t("ThreeHops");
            }
            case 2: {
                return t("TwoHops");
            }
            default: {
                return t("OneHop");
            }
        }
    }

    return (
        <div className="p-6 w-full max-w-[700px]">
            <div className="py-2 font-semibold">{t("DefaultDownloadSettings")}</div>
            <div className="flex items-center space-x-2 py-2">
                <Checkbox
                    checked={!!settings?.libtorrent?.download_defaults?.anonymity_enabled}
                    onCheckedChange={(value) => {
                        if (settings) {
                            setSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    download_defaults: {
                                        ...settings.libtorrent.download_defaults,
                                        anonymity_enabled: !!value,
                                    },
                                },
                            });
                        }
                    }}
                    id="anonymity_enabled"
                />
                <label
                    htmlFor="anonymity_enabled"
                    className="text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70">
                    {t("DownloadAnon")}
                </label>
            </div>
            <div className="flex items-center space-x-2 py-2">
                <Checkbox
                    checked={!!settings?.libtorrent?.download_defaults?.safeseeding_enabled}
                    onCheckedChange={(value) => {
                        if (settings) {
                            setSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    download_defaults: {
                                        ...settings.libtorrent.download_defaults,
                                        safeseeding_enabled: !!value,
                                    },
                                },
                            });
                        }
                    }}
                    id="safeseeding_enabled"
                />
                <label
                    htmlFor="safeseeding_enabled"
                    className="text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70">
                    {t("SeedAnon")}
                </label>
            </div>
            <div className="mt-4 border-t pt-4 pb-2 font-semibold">{t("Hops")}</div>
            <p>{t("HopInfo")}</p>
            <div className="flex items-center py-4">
                <div className="whitespace-pre-line text-xs text-center px-2">{t("MinHops")}</div>
                <Slider
                    value={[settings?.libtorrent?.download_defaults?.number_hops ?? 1]}
                    min={1}
                    max={3}
                    step={1}
                    onValueChange={(value) => {
                        if (settings) {
                            setSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    download_defaults: {
                                        ...settings.libtorrent.download_defaults,
                                        number_hops: value[0],
                                    },
                                },
                            });
                        }
                    }}
                />
                <div className="whitespace-pre text-xs text-center px-2">{t("MaxHops")}</div>
            </div>
            <div className="flex justify-center w-full">
                <span className="text-xl text-muted-foreground font-bold">
                    {hopsToString(settings?.libtorrent?.download_defaults?.number_hops)}
                </span>
            </div>
            <div className="py-4">
                <p>
                    {t("ForMoreInfoRead")}{" "}
                    <a href="https://www.tribler.org/anonymity.html" className="font-semibold">
                        https://www.tribler.org/anonymity.html
                    </a>
                    .
                </p>
            </div>
            <SaveButton
                onClick={async () => {
                    if (settings) {
                        const response = await triblerService.setSettings(settings);
                        if (response === undefined) {
                            toast.error(`${t("ToastErrorSetSettings")} ${t("ToastErrorGenNetworkErr")}`);
                        } else if (isErrorDict(response)) {
                            toast.error(`${t("ToastErrorSetSettings")} ${response.error.message}`);
                        }
                    }
                }}
            />
        </div>
    );
}
