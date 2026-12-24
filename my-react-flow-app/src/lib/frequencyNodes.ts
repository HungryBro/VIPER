// The Frequency Domain nodes, one entry each. components/nodes/FrequencyNode.tsx draws the node from
// its entry and runners/frequency.tsx runs it; defaults are in nodeDefaults.json.

export type FrequencySetting = {
  key: string;
  label: string;
  /** Used only while the setting of this key has this value. Otherwise hidden; its value is kept. */
  when?: readonly [string, string];
} & (
  /** options: [value sent to the server, name shown] */
  | { kind: 'select'; options: readonly (readonly [string, string])[] }
  | { kind: 'number' }
  /** A list of [u, v] places on the spectrum, added and removed one by one. */
  | { kind: 'points'; max: number }
);

export type FrequencyNodeSpec = {
  /** A node of two pictures, on handles input1 and input2: the name the route takes each by. */
  inputs?: readonly { field: string; label: string }[];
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
    settings: [{ key: 'view', label: 'View', kind: 'select', options: [['magnitude', 'Magnitude (log)'], ['phase', 'Phase']] }],
  },
  'frequency-filter': {
    title: 'Frequency Filter',
    endpoint: 'filter',
    settings: [
      { key: 'mode', label: 'Mode', kind: 'select', options: [['low', 'Low pass'], ['high', 'High pass'], ['band', 'Band pass']] },
      { key: 'shape', label: 'Shape', kind: 'select', options: [['ideal', 'Ideal'], ['gaussian', 'Gaussian'], ['butterworth', 'Butterworth']] },
      { key: 'd0', label: 'D0 (pixels)', kind: 'number' },
      { key: 'd1', label: 'D1 (pixels)', kind: 'number', when: ['mode', 'band'] },
      { key: 'order', label: 'Order', kind: 'number', when: ['shape', 'butterworth'] },
    ],
  },
  'notch-filter': {
    title: 'Notch Filter',
    endpoint: 'notch',
    settings: [
      { key: 'points', label: 'Points (u, v)', kind: 'points', max: 20 },
      { key: 'r', label: 'Radius r (pixels)', kind: 'number' },
    ],
  },
  'fourier-combine': {
    title: 'Fourier Combine',
    endpoint: 'combine',
    inputs: [{ field: 'magnitude_path', label: 'Magnitude' }, { field: 'phase_path', label: 'Phase' }],
    settings: [],
  },
  'gaussian-convolution': {
    title: 'Gaussian Convolution',
    endpoint: 'convolve',
    settings: [{ key: 'sigma', label: 'Sigma (pixels)', kind: 'number' }],
  },
};

/** The settings that count with these values. */
export function usedSettings(spec: FrequencyNodeSpec, params: Record<string, unknown>): FrequencySetting[] {
  return spec.settings.filter((s) => !s.when || params[s.when[0]] === s.when[1]);
}
