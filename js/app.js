    const state = { theme: window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light' };
    const root = document.documentElement;
    const toggle = document.querySelector('[data-theme-toggle]');
    root.setAttribute('data-theme', state.theme);
    const themeIcon = () => state.theme === 'dark'
      ? '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/></svg>'
      : '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';
    const syncTheme = () => { toggle.innerHTML = themeIcon(); toggle.setAttribute('aria-label', `Switch to ${state.theme === 'dark' ? 'light' : 'dark'} mode`); };
    toggle.addEventListener('click', () => { state.theme = state.theme === 'dark' ? 'light' : 'dark'; root.setAttribute('data-theme', state.theme); syncTheme(); });
    syncTheme();

    const backToTopButton = document.getElementById('backToTopButton');
    const toggleBackToTop = () => {
      if (!backToTopButton) return;
      backToTopButton.classList.toggle('is-visible', window.scrollY > 320);
    };
    window.addEventListener('scroll', toggleBackToTop, { passive: true });
    backToTopButton?.addEventListener('click', () => {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
    toggleBackToTop();

    document.querySelectorAll('[data-scroll-target]').forEach((button) => {
      button.addEventListener('click', () => {
        const target = document.getElementById(button.dataset.scrollTarget);
        if (target) {
          target.open = true;
          target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
    });

    const formatWatts = (value) => Number.isFinite(value) ? `${value.toFixed(1)} W` : '—';
    const setText = (id, value) => { const el = document.getElementById(id); if (el) el.textContent = value; };

    const dataFiles = {};

    const loadDataFileManifest = async () => {
      try {
        const response = await fetch('./Dashboard/data-file-manifest.json', { cache: 'no-store' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        // Strip a leading UTF-8 BOM before parsing: PowerShell-written
        // manifests carry one, which would otherwise make JSON.parse throw
        // and leave the download section empty.
        const manifestText = await response.text();
        const manifest = JSON.parse(manifestText.replace(/^\uFEFF/, ''));
        // Manifest paths (e.g. "../Load/load.txt") are relative to the Dashboard
        // folder that holds the manifest; resolve them against it so fetch()
        // points at the actual data files on the server.
        const manifestDirUrl = new URL('./Dashboard/', window.location.href);
        manifest?.files?.forEach((entry) => {
          // Only POA sensors, PV, Weather, and script entries are downloadable.
          if (!['data/poa sensors', 'data/pv', 'data/weather', 'scripts'].includes(entry.type)) return;

          // Derive the parent folder for script entries (used for ZIP download).
          const parts = entry.key.split('/');
          const folder = parts.length > 1 ? parts.slice(0, -1).join('/') : null;

          dataFiles[entry.key] = {
            path: new URL(entry.path, manifestDirUrl).href,
            name: entry.name,
            label: entry.label,
            type: entry.type,
            folder: folder,
            tilt: entry.tilt,
            distance: entry.distance,
            height: entry.height,
            constantTargetW: entry.constant_target_w
          };
        });
      } catch (error) {
        console.warn('Unable to load data-file manifest:', error);
      }
    };

    const getSelectedFilterValues = () => ({
      tilt: document.getElementById('downloadTilt')?.value || '',
      distance: document.getElementById('downloadDistance')?.value || '',
      height: document.getElementById('downloadHeight')?.value || ''
    });

    const fileMatchesFilters = (fileInfo, filters, ignoredField = null) => {
      // Files without any configuration fields (tilt/distance/height), such
      // as weather data or scripts, are not tied to the filter criteria and
      // so are always available regardless of the selected filters.
      const hasConfiguration = ['tilt', 'distance', 'height'].some(
        (field) => fileInfo[field] != null && fileInfo[field] !== ''
      );
      if (!hasConfiguration) return true;
      return Object.entries(filters).every(([field, value]) => {
        if (field === ignoredField || !value) return true;
        return String(fileInfo[field] ?? '') === String(value);
      });
    };

    const getFilteredEntries = (filters = getSelectedFilterValues()) => {
      return Object.entries(dataFiles).filter(([, fileInfo]) =>
        fileMatchesFilters(fileInfo, filters)
      );
    };

    const renderDownloadFileOptions = () => {
      const container = document.getElementById('downloadFileSelector');
      if (!container) return;

      // Preserve checkbox selections across filter re-renders.
      const previouslySelected = new Set(
        [...document.querySelectorAll('input[name="dataFile"]:checked')]
          .map((input) => input.value)
      );

      const filteredEntries = getFilteredEntries();

      // Split data files (POA sensors / PV / Weather) from scripts.
      const dataEntries = filteredEntries.filter(([, info]) => info.type !== 'scripts');
      const scriptEntries = filteredEntries.filter(([, info]) => info.type === 'scripts');

      // Group data files by their DATA subfolder: POA sensors / PV / Weather.
      // Manifest keys look like "DATA/POA sensors/file.txt" → folder = parts[1].
      const dataGroups = {};
      for (const [key, info] of dataEntries) {
        const parts = key.split('/');
        const folder = parts.length >= 2 ? parts[1] : (parts[0] || 'Repository');
        if (!dataGroups[folder]) dataGroups[folder] = [];
        dataGroups[folder].push([key, info]);
      }

      // Group scripts under a "Scripts" parent, split by subfolder (FMI_api / PVSim).
      const scriptGroups = {};
      for (const [key, info] of scriptEntries) {
        const sub = info.folder ? info.folder.split('/').pop() : 'scripts';
        if (!scriptGroups[sub]) scriptGroups[sub] = [];
        scriptGroups[sub].push([key, info]);
      }

      container.innerHTML = '';
      const fragment = document.createDocumentFragment();

      // --- Data file folders: POA sensors, PV, Weather ---
      Object.entries(dataGroups)
        .sort(([a], [b]) => a.localeCompare(b))
        .forEach(([groupName, items]) => {
          const group = document.createElement('details');
          group.className = 'file-group';

          const summary = document.createElement('summary');
          summary.textContent = groupName;

          const content = document.createElement('div');
          content.className = 'file-group-content';

          items.forEach(([key, fileInfo]) => {
            const label = document.createElement('label');
            label.className = 'file-option';
            const displayName = fileInfo.label || key.replace(/^.*[\\/]/, '');
            const input = document.createElement('input');
            input.type = 'checkbox';
            input.name = 'dataFile';
            input.value = key;
            input.checked = previouslySelected.has(key);
            const text = document.createElement('span');
            text.textContent = displayName;
            label.appendChild(input);
            label.appendChild(text);
            content.appendChild(label);
          });

          group.appendChild(summary);
          group.appendChild(content);
          fragment.appendChild(group);
        });

      // --- Scripts parent folder with FMI_api / PVSim subfolders ---
      if (Object.keys(scriptGroups).length > 0) {
        const scriptsGroup = document.createElement('details');
        scriptsGroup.className = 'file-group';

        const scriptsSummary = document.createElement('summary');
        scriptsSummary.textContent = 'Scripts';

        const scriptsContent = document.createElement('div');
        scriptsContent.className = 'file-group-content';

        Object.entries(scriptGroups)
          .sort(([a], [b]) => a.localeCompare(b))
          .forEach(([sub, items]) => {
            const subGroup = document.createElement('details');
            subGroup.className = 'file-group file-subgroup';

            const subSummary = document.createElement('summary');
            subSummary.textContent = sub;

            const subContent = document.createElement('div');
            subContent.className = 'file-group-content';

            items.forEach(([key, fileInfo]) => {
              const label = document.createElement('label');
              label.className = 'file-option';
              const displayName = fileInfo.label || key.replace(/^.*[\\/]/, '');
              const input = document.createElement('input');
              input.type = 'checkbox';
              input.name = 'dataFile';
              input.value = key;
              input.checked = previouslySelected.has(key);
              const text = document.createElement('span');
              text.textContent = displayName;
              label.appendChild(input);
              label.appendChild(text);
              subContent.appendChild(label);
            });

            // Download this whole script folder (py + md) as one ZIP.
            const dlBtn = document.createElement('button');
            dlBtn.type = 'button';
            dlBtn.className = 'download-folder-zip';
            dlBtn.textContent = 'Download ZIP';
            dlBtn.addEventListener('click', async () => {
              try {
                await downloadScriptsAsZip(items.map(([k]) => k));
              } catch (error) {
                console.error('Folder ZIP download failed:', error);
              }
            });

            subContent.appendChild(dlBtn);

            subGroup.appendChild(subSummary);
            subGroup.appendChild(subContent);
            scriptsContent.appendChild(subGroup);
          });

        scriptsGroup.appendChild(scriptsSummary);
        scriptsGroup.appendChild(scriptsContent);
        fragment.appendChild(scriptsGroup);
      }

      const allLabel = document.createElement('label');
      allLabel.className = 'file-option download-all-option';
      const allInput = document.createElement('input');
      allInput.type = 'checkbox';
      allInput.name = 'dataFile';
      allInput.value = 'ALL';
      allInput.checked = previouslySelected.has('ALL');
      const allText = document.createElement('span');
      allText.textContent = 'Download all as ZIP';
      allLabel.appendChild(allInput);
      allLabel.appendChild(allText);
      fragment.appendChild(allLabel);
      container.appendChild(fragment);

      container.querySelectorAll('.file-option input[name="dataFile"]').forEach(input => {
        input.addEventListener('change', handleDownloadSelection);
      });
      updateSelectionStates();
    };

    const populateManifestFilters = () => {
      const selectors = {
        downloadTilt: 'tilt',
        downloadDistance: 'distance',
        downloadHeight: 'height'
      };
      const filters = getSelectedFilterValues();
      const entries = Object.values(dataFiles).filter(file =>
        file.tilt != null || file.distance != null || file.height != null
      );

      Object.entries(selectors).forEach(([id, field]) => {
        const select = document.getElementById(id);
        if (!select) return;

        const compatibleValues = [...new Set(
          entries
            .filter(file => fileMatchesFilters(file, filters, field))
            .map(file => file[field])
            .filter(value => value != null && value !== '')
        )].sort((a, b) => {
          const aNumber = Number(a);
          const bNumber = Number(b);
          return Number.isFinite(aNumber) && Number.isFinite(bNumber)
            ? aNumber - bNumber
            : String(a).localeCompare(String(b));
        });

        const currentValue = filters[field];
        select.innerHTML = '<option value="">All</option>';

        compatibleValues.forEach(value => {
          const option = document.createElement('option');
          option.value = value;
          option.textContent = value;
          select.appendChild(option);
        });

        select.value = compatibleValues.some(value => String(value) === String(currentValue))
          ? currentValue
          : '';
      });
    };

    const updateManifestFiltersAndFiles = () => {
      // Rebuild every selector from the current selections. This makes each
      // dropdown show only values that remain compatible with the other filters.
      populateManifestFilters();
      renderDownloadFileOptions();
    };

    const fetchDatasetText = async (fileInfo) => {
      const response = await fetch(fileInfo.path, { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status} for ${fileInfo.name}`);
      const text = await response.text();
      return text.replace(/^\uFEFF/, '');
    };

    const parseDateParts = (value) => {
      const text = String(value ?? '').trim();
      if (!text) return new Date(NaN);
      let m = text.match(/^(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})$/);
      if (m) return new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]);
      m = text.match(/^(\d{4})[-\/](\d{1,2})[-\/](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?/);
      if (m) return new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0));
      m = text.match(/^(\d{4})[-\/](\d{1,2})[-\/](\d{1,2})$/);
      if (m) return new Date(+m[1], +m[2] - 1, +m[3]);
      m = text.match(/^(\d{1,2})\/(\d{1,2})\/(\d{2,4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AP]M)?$/i);
      if (m) {
        let year = +m[3];
        if (year < 100) year += 2000;
        let hour = +m[4];
        const mer = (m[7] || '').toUpperCase();
        if (mer === 'PM' && hour < 12) hour += 12;
        if (mer === 'AM' && hour === 12) hour = 0;
        return new Date(year, +m[1] - 1, +m[2], hour, +m[5], +(m[6] || 0));
      }
      const fallback = new Date(text.replace(/-/g, '/'));
      return fallback;
    };

    // Case-insensitive timestamp column detection from the actual header.
    // Supports: datetime/date_time, separate date+time, ts/ts_utc/ts_local.
    const getTimestampInfo = (headerCells) => {
      const lower = headerCells.map((c) => String(c ?? '').trim().toLowerCase());
      const find = (...names) => {
        for (const name of names) {
          const i = lower.indexOf(name);
          if (i !== -1) return i;
        }
        return -1;
      };
      const dtIdx = find('datetime', 'date_time', 'timestamp');
      if (dtIdx !== -1) {
        return { indexes: [dtIdx], parse: (row) => parseDateParts(row[dtIdx]) };
      }
      const dateIdx = find('date');
      const timeIdx = find('time');
      if (dateIdx !== -1 && timeIdx !== -1) {
        return {
          indexes: [dateIdx, timeIdx],
          parse: (row) => parseDateParts(`${row[dateIdx]} ${row[timeIdx]}`)
        };
      }
      const tsIdx = find('ts', 'ts_utc', 'ts_local');
      if (tsIdx !== -1) {
        return { indexes: [tsIdx], parse: (row) => parseDateParts(row[tsIdx]) };
      }
      return { indexes: [0], parse: (row) => parseDateParts(row[0]) };
    };

    const formatLocalStamp = (date) => {
      const pad = (n) => String(n).padStart(2, '0');
      return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
             `_${pad(date.getHours())}-${pad(date.getMinutes())}`;
    };

    const formatDownloadName = (fileKey, from, to) => {
      const baseName = fileKey.split('/').pop()?.replace(/\.(txt|csv)$/i, '') || fileKey;
      const fromPart = from ? formatLocalStamp(from) : 'begin';
      const toPart = to ? formatLocalStamp(to) : 'end';
      return `${baseName}_${fromPart}_${toPart}.csv`;
    };

    // Split one delimited line. Only the carriage return is stripped from the
    // raw line - never trim() the whole line, otherwise trailing empty
    // fields (e.g. load rows ending in a tab) are lost.
    const splitRow = (line, delim) => {
      const raw = String(line ?? '').replace(/\r$/, '');
      if (!raw.trim()) return [];
      return raw.split(delim).map((cell) => cell.trim());
    };

    const parseCsvLine = (line) => {
      const raw = String(line ?? '').replace(/\r$/, '');
      const cells = [];
      let current = '';
      let inQuotes = false;
      for (let i = 0; i < raw.length; i++) {
        const ch = raw[i];
        if (inQuotes) {
          if (ch === '"' && raw[i + 1] === '"') { current += '"'; i++; }
          else if (ch === '"') inQuotes = false;
          else current += ch;
        } else if (ch === '"') inQuotes = true;
        else if (ch === ',') { cells.push(current.trim()); current = ''; }
        else current += ch;
      }
      cells.push(current.trim());
      return cells;
    };

    // Weather-station export: 2-row preamble, then rows of
    // time,status,name1,value1,name2,value2,...
    const parseWeatherStationCsv = (nonEmptyLines) => {
      const header = ['datetime', 'status'];
      const rows = [];
      for (const line of nonEmptyLines) {
        const cells = parseCsvLine(line);
        if (!cells[0] || !/\d/.test(cells[0])) continue;
        const date = parseDateParts(cells[0]);
        if (Number.isNaN(date.getTime())) continue;
        if (rows.length === 0) {
          for (let i = 2; i + 1 < cells.length; i += 2) {
            header.push(cells[i] || `col${header.length}`);
          }
        }
        const row = [cells[0], cells[1] ?? ''];
        for (let i = 2; i + 1 < cells.length; i += 2) row.push(cells[i + 1] ?? '');
        rows.push({ date, cells: row });
      }
      return { headerCells: header, rows };
    };

    // Detect delimiter from the header line. Tabs win because tab-separated
    // datasets also contain commas as decimal separators (e.g. "43,82").
    const detectDelimiter = (headerLine) => (headerLine.includes('\t') ? '\t' : ',');

    const parseDataset = (text, fileInfo) => {
      const clean = String(text ?? '').replace(/^\uFEFF/, '');
      const nonEmpty = [];
      for (const line of clean.split(/\r?\n/)) {
        if (line.trim() !== '') nonEmpty.push(line);
      }
      if (!nonEmpty.length) return { headerCells: [], rows: [] };

      if (/\.csv$/i.test(fileInfo.name) && !nonEmpty[0].includes('\t')) {
        return parseWeatherStationCsv(nonEmpty);
      }

      const headerLine = nonEmpty[0];
      // Free-text files (e.g. Scripts/mods.txt) have no tab structure;
      // export every line as a single-column CSV.
      if (!headerLine.includes('\t')) {
        return {
          headerCells: ['line'],
          rows: nonEmpty.map((line) => ({ date: null, cells: [line.replace(/\r$/, '')] }))
        };
      }

      const delim = detectDelimiter(headerLine);
      const headerCells = splitRow(headerLine, delim);
      const { parse } = getTimestampInfo(headerCells);
      const rows = [];
      for (const line of nonEmpty.slice(1)) {
        const cells = splitRow(line, delim);
        if (!cells.length) continue;
        rows.push({ date: parse(cells), cells });
      }
      return { headerCells, rows };
    };

    const rowPassesDateFilter = (row, fromDate, toDate) => {
      if (!fromDate && !toDate) return true;
      if (!row.date || Number.isNaN(row.date.getTime())) return false;
      if (fromDate && row.date < fromDate) return false;
      if (toDate && row.date > toDate) return false;
      return true;
    };

    // Quote CSV fields containing commas (e.g. the decimal separators in
    // irradiance values), quotes, tabs, or newlines, per RFC 4180.
    const csvField = (value) => {
      const s = String(value ?? '');
      return /[",\r\n\t]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const csvLine = (cells) => cells.map(csvField).join(',');

    const getDateRange = () => {
      const fromValue = document.getElementById('downloadFrom').value;
      const toValue = document.getElementById('downloadTo').value;
      return {
        fromDate: fromValue ? new Date(fromValue) : null,
        toDate: toValue ? new Date(toValue) : null
      };
    };

    const buildCsvPayload = async (fileKey, fromDate, toDate) => {
      const fileInfo = dataFiles[fileKey];
      if (!fileInfo) throw new Error(`Unsupported dataset: ${fileKey}`);
      const text = await fetchDatasetText(fileInfo);
      const { headerCells, rows } = parseDataset(text, fileInfo);
      const out = [csvLine(headerCells)];
      for (const row of rows) {
        if (rowPassesDateFilter(row, fromDate, toDate)) out.push(csvLine(row.cells));
      }
      return out.join('\n');
    };

    // Format a Date as a local minute-bucket key (e.g. "YYYY-MM-DD HH:MM").
    // Uses local get* accessors so the bucket matches the raw local log lines
    // with no timezone shifting.
    const toMinuteKey = (date) => {
      const pad = (n) => String(n).padStart(2, '0');
      return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
             `${pad(date.getHours())}:${pad(date.getMinutes())}`;
    };

    const buildCombinedCsvPayload = async (fileKeys, fromDate, toDate) => {
      const files = await Promise.all(fileKeys.map(async (fileKey) => {
        const fileInfo = dataFiles[fileKey];
        if (!fileInfo) throw new Error(`Unsupported dataset: ${fileKey}`);
        const text = await fetchDatasetText(fileInfo);
        const { headerCells, rows } = parseDataset(text, fileInfo);
        const { indexes: timestampIndexes } = getTimestampInfo(headerCells);
        const dataHeader = headerCells.filter((_, i) => !timestampIndexes.includes(i));

        // Map minute-bucket -> data cells (timestamp columns removed).
        const minuteRows = new Map();
        for (const row of rows) {
          if (!row.date || Number.isNaN(row.date.getTime())) continue;
          if (fromDate && row.date < fromDate) continue;
          if (toDate && row.date > toDate) continue;
          const key = toMinuteKey(row.date);
          const dataCells = row.cells.filter((_, i) => !timestampIndexes.includes(i));
          // Keep the last reading within the same minute.
          minuteRows.set(key, dataCells);
        }
        return { fileInfo, dataHeader, minuteRows };
      }));

      // Header: shared datetime column + each file's data columns. Per the
      // file-naming convention (variable_tilt_distance_height) filter-scoped
      // variables are unique, so collisions are not expected; still guard by
      // appending a numeric suffix if one occurs.
      const usedNames = new Set();
      const columnOwners = [];
      for (const file of files) {
        for (const name of file.dataHeader) {
          let unique = name;
          let n = 1;
          while (usedNames.has(unique)) { n += 1; unique = `${name}_${n}`; }
          usedNames.add(unique);
          columnOwners.push({ file, originalName: name, uniqueName: unique });
        }
      }

      // Union of all minute keys (outer join), sorted ascending.
      const allMinutes = new Set();
      for (const file of files) file.minuteRows.forEach((_, key) => allMinutes.add(key));
      const sortedMinutes = [...allMinutes].sort();

      // Pre-compute per-file column slices so cells map directly to output columns.
      const fileSlices = [];
      let offset = 0;
      for (const file of files) {
        const count = file.dataHeader.length;
        fileSlices.push({ file, start: offset, count });
        offset += count;
      }

      const header = csvLine(['datetime', ...columnOwners.map((c) => c.uniqueName)]);
      const rows = sortedMinutes.map((minute) => {
        const cells = new Array(columnOwners.length).fill('');
        for (const slice of fileSlices) {
          const fileCells = slice.file.minuteRows.get(minute);
          if (fileCells) {
            for (let i = 0; i < slice.count; i++) {
              cells[slice.start + i] = fileCells[i] ?? '';
            }
          }
        }
        return csvLine([minute, ...cells]);
      });

      return [header, ...rows].join('\n');
    };

    const formatCombinedName = (fileKeys, fromDate, toDate) => {
      const fromPart = fromDate ? formatLocalStamp(fromDate) : 'begin';
      const toPart = toDate ? formatLocalStamp(toDate) : 'end';
      const tilt = document.getElementById('downloadTilt')?.value || '';
      const distance = document.getElementById('downloadDistance')?.value || '';
      const height = document.getElementById('downloadHeight')?.value || '';
      const suffixParts = [];
      if (tilt) suffixParts.push(`tilt${tilt}`);
      if (distance) suffixParts.push(`distance${distance}`);
      if (height) suffixParts.push(`height${height}`);
      const suffix = suffixParts.length
        ? suffixParts.join('_')
        : `${fileKeys.length}files`;
      return `combined_${suffix}_${fromPart}_${toPart}.csv`;
    };

    const downloadCombined = async (fileKeys, fromDate, toDate) => {
      const payload = await buildCombinedCsvPayload(fileKeys, fromDate, toDate);
      const blob = new Blob([payload], { type: 'text/csv;charset=utf-8' });
      downloadBlob(blob, formatCombinedName(fileKeys, fromDate, toDate));
    };

    // Download all script files belonging to the same subfolder as a ZIP.
    // The manifest contains one entry per file in the folder; we fetch each
    // and add it to the ZIP so the entire subfolder (including readmes) is
    // delivered. Files are placed under a top-level folder named after the
    // script folder (e.g. FMI_api/weather_fmi.py) so extracting the ZIP
    // yields the complete folder with its py + md files.
    const downloadScriptsAsZip = async (fileKeys) => {
      if (!window.JSZip) throw new Error('ZIP export is unavailable in this browser.');
      const zip = new JSZip();
      // Group keys by their parent folder so each folder becomes a ZIP.
      const byFolder = {};
      for (const key of fileKeys) {
        const info = dataFiles[key];
        if (!info || info.type !== 'scripts') continue;
        const folder = info.folder || 'scripts';
        if (!byFolder[folder]) byFolder[folder] = [];
        byFolder[folder].push(key);
      }
      for (const [folder, keys] of Object.entries(byFolder)) {
        const folderName = folder.split('/').pop() || 'scripts';
        for (const key of keys) {
          const info = dataFiles[key];
          const text = await fetchDatasetText(info);
          zip.file(`${folderName}/${info.name}`, text);
        }
      }
      const blob = await zip.generateAsync({ type: 'blob' });
      const stamp = new Date().toISOString().slice(0, 10);
      const folderNames = Object.keys(byFolder).map((f) => f.split('/').pop() || f);
      const name = folderNames.length === 1
        ? `${folderNames[0]}-${stamp}.zip`
        : `scripts-${stamp}.zip`;
      downloadBlob(blob, name);
    };

    // Append the anchor to the document and revoke the object URL on a
    // timeout - revoking synchronously after click() cancels the download
    // in some browsers.
    const downloadBlob = (blob, fileName) => {
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = fileName;
      anchor.style.display = 'none';
      document.body.appendChild(anchor);
      anchor.click();
      setTimeout(() => {
        anchor.remove();
        URL.revokeObjectURL(url);
      }, 1500);
    };

    const downloadFile = async (fileKey, fromDate, toDate) => {
      const payload = await buildCsvPayload(fileKey, fromDate, toDate);
      const blob = new Blob([payload], { type: 'text/csv;charset=utf-8' });
      downloadBlob(blob, formatDownloadName(fileKey, fromDate, toDate));
    };

    const downloadAllAsZip = async () => {
      if (!window.JSZip) throw new Error('ZIP export is unavailable in this browser.');
      const { fromDate, toDate } = getDateRange();
      const zip = new JSZip();
      const selectedTilt = document.getElementById('downloadTilt')?.value || '';
      const selectedDistance = document.getElementById('downloadDistance')?.value || '';
      const selectedHeight = document.getElementById('downloadHeight')?.value || '';
      const fileKeys = getFilteredEntries({
        tilt: selectedTilt,
        distance: selectedDistance,
        height: selectedHeight
      }).map(([fileKey]) => fileKey);

      // Separate script entries (ZIP per folder) from data files (CSV each).
      const scriptKeys = fileKeys.filter((key) => dataFiles[key]?.type === 'scripts');
      const dataKeys = fileKeys.filter((key) => dataFiles[key]?.type !== 'scripts');

      if (scriptKeys.length > 0) {
        await downloadScriptsAsZip(scriptKeys);
      }

      for (const fileKey of dataKeys) {
        const payload = await buildCsvPayload(fileKey, fromDate, toDate);
        zip.file(formatDownloadName(fileKey, fromDate, toDate), payload);
      }

      if (dataKeys.length > 0) {
        const blob = await zip.generateAsync({ type: 'blob' });
        const stamp = new Date().toISOString().slice(0, 10);
        downloadBlob(blob, `pv-data-export-${stamp}.zip`);
      }
    };

    const updateSelectionStates = () => {
      document.querySelectorAll('.file-option input[name="dataFile"]').forEach((input) => {
        const label = input.closest('label');
        if (label) {
          label.classList.toggle('is-selected', input.checked);
        }
      });
    };

    const handleDownloadSelection = (event) => {
      const input = event.target;
      if (!input.matches('input[name="dataFile"]')) return;

      if (input.value === 'ALL') {
        // "Download all as ZIP" mirrors the currently filtered files: check (or
        // uncheck) the corresponding configuration checkboxes accordingly.
        document.querySelectorAll('input[name="dataFile"]').forEach((otherInput) => {
          if (otherInput !== input && otherInput.value !== 'ALL') {
            otherInput.checked = input.checked;
          }
        });
      } else if (input.checked) {
        // Selecting a specific file supersedes the ZIP-all selection.
        const zipInput = document.querySelector('input[name="dataFile"][value="ALL"]');
        if (zipInput) zipInput.checked = false;
      }

      updateSelectionStates();
    };

    const downloadDataset = async () => {
      const selectedInputs = document.querySelectorAll('input[name="dataFile"]:checked');
      const exportAll = document.querySelector('input[name="dataFile"][value="ALL"]:checked');
      if (exportAll) {
        await downloadAllAsZip();
        return;
      }
      if (!selectedInputs.length) throw new Error('Select at least one dataset file.');
      const { fromDate, toDate } = getDateRange();
      const fileKeys = [...selectedInputs].map((input) => input.value);

      if (fileKeys.length === 1) {
        const key = fileKeys[0];
        if (dataFiles[key]?.type === 'scripts') {
          await downloadScriptsAsZip([key]);
        } else {
          await downloadFile(key, fromDate, toDate);
        }
        return;
      }

      // Separate scripts (ZIP per folder) from data files (CSV or combined).
      const scriptKeys = fileKeys.filter((key) => dataFiles[key]?.type === 'scripts');
      const dataKeys = fileKeys.filter((key) => dataFiles[key]?.type !== 'scripts');

      if (scriptKeys.length > 0) {
        await downloadScriptsAsZip(scriptKeys);
      }

      if (dataKeys.length === 0) return;

      if (dataKeys.length === 1) {
        await downloadFile(dataKeys[0], fromDate, toDate);
        return;
      }

      const mergeableKeys = dataKeys.filter((key) => dataFiles[key]?.type !== 'scripts');
      if (mergeableKeys.length >= 2) {
        await downloadCombined(mergeableKeys, fromDate, toDate);
      } else {
        for (const key of dataKeys) {
          await downloadFile(key, fromDate, toDate);
        }
      }
    };

    async function initializeDownloadSection() {
      await loadDataFileManifest();
      populateManifestFilters();
      renderDownloadFileOptions();
      ['downloadTilt', 'downloadDistance', 'downloadHeight'].forEach(id => {
        document.getElementById(id)?.addEventListener('change', updateManifestFiltersAndFiles);
      });

      document.getElementById('clearDownloadFilters')?.addEventListener('click', () => {
        ['downloadTilt', 'downloadDistance', 'downloadHeight'].forEach(id => {
          const select = document.getElementById(id);
          if (select) select.value = '';
        });

        updateManifestFiltersAndFiles();
      });

      document.getElementById('clearFileSelection')?.addEventListener('click', () => {
        document.querySelectorAll('input[name="dataFile"]:checked').forEach((input) => {
          input.checked = false;
        });

        updateSelectionStates();
      });

      document.getElementById('downloadButton')?.addEventListener('click', downloadDataset);
    }

    initializeDownloadSection();

    async function loadDashboardData() {
      try {
        const response = await fetch(`./Dashboard/dashboard_values.json?ts=${Date.now()}`, { cache: 'no-store' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();

        const toNum = (value) => {
          if (value === null || value === undefined || value === '') return NaN;
          const n = Number(value);
          return Number.isFinite(n) ? n : NaN;
        };

        const target = toNum(data?.scenario?.current_target_w);
        const load = toNum(data?.load?.load_active_total_w);
        const pv = toNum(data?.pv?.pv_power_total_w);
        const pv1 = toNum(data?.pv?.pv1_power_w);
        const pv2 = toNum(data?.pv?.pv2_power_w);
        const batteryVoltage = toNum(data?.pv?.battery_voltage_V);
        // PV balance = PV total - Load total. When PV total is 0 (e.g. at
        // night, or while the inverter is off) the balance equals the full
        // negative load draw, i.e. power taken from the grid.
        const balance = Number.isFinite(pv) && Number.isFinite(load) ? pv - load : NaN;

        const seenPlotKeys = new Set();
        const renderMetric = (id, label, file, key, valueHtml) => {
          const el = document.getElementById(id);
          if (!el) return;
          const parent = el.closest('.kv') || el.parentElement;
          if (!parent) return;
          if (file && key && !seenPlotKeys.has(`${file}|${key}`)) {
            parent.innerHTML = `<span class="k">${label}</span><span class="v" id="${id}">${valueHtml}</span>`;
            seenPlotKeys.add(`${file}|${key}`);
          } else {
            parent.innerHTML = `<span class="k">${label}</span><span class="v" id="${id}">${valueHtml}</span>`;
          }
        };

        renderMetric('targetPower', 'Target power', null, null, formatWatts(target));
        renderMetric('loadTotal', 'Load total', 'Load', 'power_w', formatWatts(load));
        renderMetric('pvTotal', 'PV total', 'PV', 'pv_power_total_W', formatWatts(pv));
        renderMetric('pvBalance', 'PV balance', null, null, Number.isFinite(balance) ? `${balance >= 0 ? '+' : ''}${balance.toFixed(1)} W` : '—');
        const activeScenarioName = data?.scenario?.active_scenario ?? '—';
        setText('activeScenarioPill', activeScenarioName);
        setText('scenarioText', `Active scenario:`);
        renderMetric('pv1Power', 'PV1 power', 'PV', 'pv_power_1_W', formatWatts(pv1));
        renderMetric('pv2Power', 'PV2 power', 'PV', 'pv_power_2_W', formatWatts(pv2));
        setText('batteryVoltage', Number.isFinite(batteryVoltage) ? `${batteryVoltage.toFixed(1)} V` : '—');
        setText('scenarioTs', data?.scenario?.source_ts_local ?? '—');
        setText('loadTs', data?.load?.source_ts_local ?? '—');
        setText('pvTs', data?.pv?.source_ts_local ?? '—');
        setText('dataTimestamp', `Data timestamp: ${data?.last_push_ts ?? data?.ts_local ?? '—'}`);
        setText('statusText', 'Connected');

        const sensors = data?.sensors ?? {};
        const weather = data?.weather ?? {};

        const mapSensorToPlot = (name) => {
          if (name && name.startsWith('Ge_')) {
            const suffix = name.split('_')[1] || '';
            return { file: 'POA sensors', key: `Eg_${suffix}` };
          }
          if (/^TC\d+$/.test(name)) {
            return { file: 'POA sensors', key: name.replace('TC', 'T') };
          }
          return null;
        };

        const makeSensorRows = (items) => Object.entries(items).map(([name, value]) => {
          const mapping = mapSensorToPlot(name);
          if (mapping) {
            if (seenPlotKeys.has(`${mapping.file}|${mapping.key}`)) {
              return `<div class="kv"><span class="k">${name}</span><span class="v">${value}</span></div>`;
            }
            seenPlotKeys.add(`${mapping.file}|${mapping.key}`);
            return `<div class="kv"><span class="k">${name}</span><span class="v">${value}</span></div>`;
          }
          return `<div class="kv"><span class="k">${name}</span><span class="v">${value}</span></div>`;
        }).join('');

        const geSensors = {
          Ge_front: sensors.Ge_front ?? '—',
          Ge_back: sensors.Ge_back ?? '—'
        };

        const tcSensors = {
          TC1: sensors.TC1 ?? '—',
          TC2: sensors.TC2 ?? '—',
          TC3: sensors.TC3 ?? '—',
          TC4: sensors.TC4 ?? '—'
        };

        setText('weatherGHI', weather.GHI ?? '—');
        setText('weatherRHI', weather.RHI ?? '—');
        setText('weatherAirTemp', weather.AirTemp ?? '—');
        setText('weatherWindSpeed', weather.WindSpeed ?? '—');
        setText('weatherWindDirection', weather.WindDirection ?? '—');
        setText('weatherSnowDepth', weather.SnowDepth ?? '—');

        document.getElementById('geSensorGrid').innerHTML = makeSensorRows(geSensors);
        document.getElementById('tcSensorGrid').innerHTML = makeSensorRows(tcSensors);
      } catch (error) {
        setText('statusText', 'Fetch error');
        document.getElementById('statusText').className = 'v accent-warn';
        setText('activeScenarioPill', 'No active scenario');
        setText('dataTimestamp', 'Data timestamp: —');
        document.getElementById('scenarioText').textContent = `Unable to read dashboard_values.json. Check that the JSON file is in the same folder as this HTML page.`;
      }
    }

    loadDashboardData();
    setInterval(loadDashboardData, 60000);
