import { useCallback, useEffect, useState } from "react";

export interface AppConfig {
  ollamaHost: string;
  ollamaModel: string;
  projectPath: string | null;
}

export function useConfig() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    window.ipc
      .invoke<AppConfig>("config:get")
      .then((c) => setConfig(c))
      .finally(() => setLoading(false));
  }, []);

  const save = useCallback(
    async (patch: Partial<AppConfig>) => {
      if (!config) return;
      const next = { ...config, ...patch };
      const saved = await window.ipc.invoke<AppConfig>("config:set", next);
      setConfig(saved);
      return saved;
    },
    [config],
  );

  return { config, loading, save };
}
