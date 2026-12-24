// The Frequency Domain nodes, one entry each. components/nodes/FrequencyNode.tsx draws the node from
// its entry and runners/frequency.tsx runs it; defaults are in nodeDefaults.json.

export type FrequencySetting = {
  key: string;
  label: string;
  /** [value sent to the server, name shown] */
  options: readonly (readonly [string, string])[];
};

export type FrequencyNodeSpec = {
  title: string;
  /** Path under /api/frequency. */
  endpoint: string;
  /** The picture is a spectrum: draw its u, v axes and read the frequency under the pointer. */
  axes?: boolean;
  settings: readonly FrequencySetting[];
};

export const FREQUENCY_NODES: Record<string, FrequencyNodeSpec> = {
  'fourier-spectrum': {
    title: 'Fourier Spectrum',
    endpoint: 'spectrum',
    axes: true,
    settings: [{ key: 'view', label: 'View', options: [['magnitude', 'Magnitude (log)'], ['phase', 'Phase']] }],
  },
};
