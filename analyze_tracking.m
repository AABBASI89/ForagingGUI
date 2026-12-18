%% analyze_tracking.m
% Author - Aamir Abbasi
% Per-mouse learning analysis for ForagingGUI tracking.csv files.
%
% Folder layout:  dataRoot / <mouse ID> / <date folder (one per day)> / tracking_<date>_<time>.csv
% (older sessions with a plain tracking.csv are read too; if a day folder holds several
% sessions, the newest one is used)
% Each mouse is analyzed separately. Sessions are ordered by folder name
% (timestamp), so session 1 = day 1.
%
% Preprocessing (before any analysis):
%   - leading / trailing untracked frames (x = y = -1) are ignored
%   - untracked frames in the middle of the recording are linearly interpolated
%   - positions are smoothed with a 3rd order Savitzky-Golay filter (sgolayfilt)
%   - ROI occupancy is recomputed from the cleaned positions
%
% Trial definition: a RUN from the red ROI back to the red ROI. It starts at the
% last frame inside the red ROI before the mouse leaves and ends at the first
% frame back inside the red ROI. The trial is successful (rewarded) if a reward
% was delivered during the run, taken from session_events.csv. Reward logic of
% the GUI: a green ROI entry only counts while the task is armed (WAIT_FOR_GREEN);
% after a reward it is re-armed only once the IR beam is broken and cleared, so
% later green entries before that are ignored. The logged GreenEntry events are
% exactly the armed entries, so the green epoch split uses the GreenEntry that
% led to the reward.
%
% Output per mouse:
%   - dropout statistics (raw data) and trial / reward-rate summary for each day
%     printed in the command window (dropout figures only if plotDropout = true)
%   - one trajectory figure per mouse: one subplot per day, successful (magenta) and
%     unsuccessful (gray) runs overlaid
%   - example single-trial figures for chosen mouse / day / trial numbers
%     (only if exampleTrials is set)
%   - one learning-within-day figure (all sessions overlaid, one color per session)
%   - one timing + running-speed distribution figure (all sessions overlaid;
%     only if plotTimingSpeedOverlay = true)
%   - one running-speed-across-days figure (distributions, median/IQR, 95th percentile)
% Output across mice (after all mice are processed):
%   - one learning-across-days figure with all mice (one color per mouse, legend):
%     rewards, reward rate, % successful trials, median timing / speed per day

clear; clc; close all;
set(0, 'DefaultFigureWindowStyle', 'normal');
set(0, 'DefaultFigurePosition', [50 50 1400 850]);

% ---- Settings -----------------------------------------------------------
dataRoot   = 'Z:\ResearchHome\Groups\schwagrp\home\common\LC_Learning\Behavior_histology_data\Hidden_Target_Foraging';
mice       = {};                           % mouse folders to analyze; {} = all folders in dataRoot
maxSessions = 9;                                     % use at most this many sessions (days) per mouse (earliest first)
trackFile  = 'tracking.csv';                         % file name inside each session (the _<date>_<time> stamp is found automatically)
eventsFile = 'session_events.csv';                   % event log inside each session (rewards, green entries)
plotDropout = false;                                 % true = also plot dropout statistics for each day
plotPerDayDetail = false;                            % true = also one timing + per-trial speed heat map figure per day
plotTimingSpeedOverlay = false;                      % true = timing + running-speed distributions, all sessions overlaid

% Example single-trial plots: one row per figure = {mouse, day, trial numbers}
% e.g. exampleTrials = {'12085_WT', 3, [1 5 8]; '12087_WT', 8, 1:6};
exampleTrials = {'12087_WT', 1, 1:24; '12087_WT', 9, 1:24}; %cell(0, 3);                          % empty = none

% Saving figures (one folder per mouse under saveDir)
saveFigs    = false;                                 % true = save all figures after each mouse
saveDir     = fullfile(fileparts(mfilename('fullpath')), 'figures');
saveFormats = {'png', 'fig'};                        % any of 'png' (200 dpi), 'pdf' (vector, slow for trajectory plots), 'fig' (editable in MATLAB)
combinedPdf = true;                                  % also one multi-page <mouse>_all_figures.pdf
closeAfterSave = true;                               % close figures once saved (keeps memory low)
longDropFrames = 30;                                 % "long" dropout threshold (frames)
invertY    = true;                                   % camera coordinates: y grows downward

% Position cleaning
sgolayOrder   = 3;                                   % Savitzky-Golay polynomial order
sgolayWindowS = 1;                                 % Savitzky-Golay window (s); converted to an odd number of frames

% Trial parsing
minRunS = 1;                                         % ignore red-ROI exits shorter than this (s), e.g. jitter at the ROI border

% ROIs drawn as boxes on the trajectory plots: [X Y Width Height] in px
roiNames = {'ROI1', 'ROI2'};
roiRects = [832  549  282  367;     % ROI1 (green: reward)
            612 1253  208  179];    % ROI2 (red: trial start / end)

% Pixel -> cm calibration from the green ROI (ROI1) real size [width height]
greenRoiCm = [14 18];
cmPerPx    = mean(greenRoiCm ./ roiRects(1, 3:4));   % one isotropic scale (~0.049 cm/px)
roiRectsCm = roiRects * cmPerPx;                     % ROI boxes in cm
arenaCm    = [75 75];                                % axis extent of all trajectory plots [X Y] (cm)
roiColors = [0 0.8 0;               % ROI1 green
             1 0   0];              % ROI2 red
roiLineWidth = 3;
trajColors   = [0.6 0.6 0.6;        % unsuccessful runs (gray)
                1 0 1];             % successful runs (magenta)
trialColor   = [0 0 0];             % example single-trial panels
startColor = [0 0 0];               % trial start marker (black)
endColor   = [0.9 0.5 0];           % trial end / return to red ROI marker (orange)
dayColor   = [0 0.45 0.74];         % learning plots across days
dayPalette = [0     0.45  0.70;         % overlaid sessions: one distinct color per session
              0.84  0.37  0;            %   (colorblind-friendly; cycles if > 8 sessions)
              0     0.62  0.45;
              0.55  0.20  0.70;
              0.90  0.70  0;
              0.34  0.71  0.91;
              0.80  0.47  0.65;
              0.30  0.30  0.30];

% Running speed (cm/s) and timing histograms
speedMax       = 50;                 % upper edge of speed histograms (cm/s)
speedBinWidth  = 1;                  % speed histogram bin width (cm/s)
timeBinWidth   = 1;                  % trial-timing histogram bin width (s)
epochColors    = [0.2 0.4 0.8;       % start -> green ROI
                  0.6 0.2 0.7];      % green ROI -> return to red ROI
epochFields    = {'speedStartToGreen', 'speedGreenToRed'};
epochNames     = {'Trial onset to green ROI', 'Green ROI to red ROI'};
speedEdges     = 0:speedBinWidth:speedMax;
speedCenters   = speedEdges(1:end-1) + speedBinWidth/2;

timingPanels = {'duration',      'Total trial duration (s)';
                'tStartToGreen', 'Trial start to first green ROI entry (s)';
                'tGreenToRed',   'First green ROI entry to return to red ROI (s)'};

% Learning metrics: field, axis label, log y-scale. Duration covers all runs;
% the epoch metrics exist for successful trials only.
metrics = { ...
    'duration',             'Total trial duration (s)',            true;
    'tStartToGreen',        'Trial onset to green ROI (s)',        true;
    'tGreenToRed',          'Green ROI to red ROI (s)',            true;
    'medSpeedStartToGreen', 'Median speed, onset to green (cm/s)', false;
    'medSpeedGreenToRed',   'Median speed, green to red (cm/s)',   false};

cfg = struct('cmPerPx', cmPerPx, 'sgolayOrder', sgolayOrder, ...
    'sgolayWindowS', sgolayWindowS, 'minRunS', minRunS);

%% ---- Find mice and sessions --------------------------------------------
if isempty(mice)
    d = dir(dataRoot);
    mice = sort({d([d.isdir] & ~startsWith({d.name}, '.')).name});
end

summ = struct('mouse', {}, 'nDays', {}, 'rewards', {}, 'rewardHz', {}, 'pctSucc', {}, ...
    'q25', {}, 'q50', {}, 'q75', {});                    % per-mouse summaries for the all-mice figure

for m = 1:numel(mice)
    mouse = mice{m};
    figsBefore = findall(0, 'type', 'figure');
    d = dir(fullfile(dataRoot, mouse));
    sessions = sort({d([d.isdir] & ~startsWith({d.name}, '.')).name});
    trackPaths = cell(size(sessions));
    eventPaths = cell(size(sessions));
    for k = 1:numel(sessions)
        [trackPaths{k}, eventPaths{k}] = sessionFiles(fullfile(dataRoot, mouse, sessions{k}), trackFile, eventsFile);
    end
    hasData    = ~cellfun(@isempty, trackPaths);
    sessions   = sessions(hasData);
    trackPaths = trackPaths(hasData);
    eventPaths = eventPaths(hasData);
    if numel(sessions) > maxSessions
        fprintf('%s: %d sessions found, using the first %d\n', mouse, numel(sessions), maxSessions);
        sessions   = sessions(1:maxSessions);
        trackPaths = trackPaths(1:maxSessions);
        eventPaths = eventPaths(1:maxSessions);
    end
    nS = numel(sessions);
    fprintf('\n===== Mouse %s: %d sessions =====\n', mouse, nS);
    if nS == 0, continue; end

    %% ---- Load, clean, dropout statistics, parse trials ------------------
    data   = cell(1, nS);
    stats  = cell(1, nS);
    trials = cell(1, nS);
    sessT0 = nan(1, nS);                                 % first tracked timestamp (s)
    sessDur = nan(1, nS);                                % tracked session duration (s)
    nRew    = zeros(1, nS);                              % rewards delivered (event log)
    rewardT = cell(1, nS);                               % reward times (min from session start)
    for s = 1:nS
        T = readtable(trackPaths{s}, 'TextType', 'string');
        if ~islogical(T.Tracked), T.Tracked = strcmpi(string(T.Tracked), "true"); end
        stats{s}  = dropoutStats(T);                     % on the raw data
        T         = cleanTracking(T, cfg);               % interpolate + Savitzky-Golay
        data{s}   = T;
        ev        = readEvents(eventPaths{s});
        trials{s} = parseTrials(T, roiRects, cfg, ev);

        valid = find(~isnan(T.Xs));
        sessT0(s)  = T.Timestamp(valid(1));
        sessDur(s) = T.Timestamp(valid(end)) - sessT0(s);
        nRew(s)    = numel(ev.rewardFrames);
        rewardT{s} = (T.Timestamp(frameRows(T.Frame, ev.rewardFrames)) - sessT0(s)) / 60;

        st = stats{s};
        fprintf('Day %d (%s)\n', s, sessions{s});
        fprintf('  dropouts: %d frames, leading=%d, mid dropouts=%d (%.2f%%), episodes=%d, single=%d, >%d=%d, longest=%d\n', ...
            st.nFrames, st.leading, st.midFrames, st.pctMid, st.nEpisodes, ...
            sum(st.epLen == 1), longDropFrames, sum(st.epLen > longDropFrames), max([st.epLen; 0]));
        tr = trials{s};
        nSucc = sum([tr.success]);
        fprintf('  trials: %d runs, %d successful (%.1f%%)\n', ...
            numel(tr), nSucc, 100 * nSucc / max(numel(tr), 1));
        fprintf('  rewards: %d delivered (event log), %d in a counted run, %d armed green entries; reward rate %.4f Hz (%.2f/min) over %.1f min\n', ...
            nRew(s), sum([tr.nRewards]), numel(ev.greenFrames), nRew(s) / sessDur(s), ...
            60 * nRew(s) / sessDur(s), sessDur(s) / 60);
    end

    nRuns   = cellfun(@numel, trials);
    nSucc   = cellfun(@(t) sum([t.success]), trials);    % runs with a reward
    pctSucc = 100 * nSucc ./ max(nRuns, 1);  pctSucc(nRuns == 0) = NaN;
    rewardHz = nRew ./ sessDur;                          % rewards per second

    %% ---- Plot dropout statistics (optional) -----------------------------
    if plotDropout
        for s = 1:nS
            T = data{s};  st = stats{s};
            figure('Name', sprintf('%s day %d dropouts', mouse, s), 'Color', 'w');
            tl = tiledlayout(1, 3, 'TileSpacing', 'compact');
            title(tl, sprintf('%s day %d (%s): dropout statistics', mouse, s, sessions{s}), 'Interpreter', 'none');

            nexttile;                                        % episode length histogram
            if ~isempty(st.epLen)
                histogram(st.epLen, 'BinMethod', 'integers');
            end
            set(gca, 'YScale', 'log');
            xlabel('Dropout length (frames)'); ylabel('Episodes');
            title(sprintf('%d episodes', st.nEpisodes));

            nexttile;                                        % episode start time vs length
            stem(T.Timestamp(st.epStart) / 60, st.epLen, 'Marker', 'none');
            yline(longDropFrames, 'r--');
            xlabel('Time (min)'); ylabel('Length (frames)');
            title('Dropout timeline');

            nexttile;                                        % dropout fraction per minute
            mins = floor(T.Timestamp / 60) + 1;
            lost = ~T.Tracked;  lost(1:st.leading) = false;
            pct  = 100 * accumarray(mins, lost, [], @mean);
            bar(0:numel(pct)-1, pct, 1);
            xlabel('Time (min)'); ylabel('% frames lost');
            title(sprintf('Mid-recording dropouts: %.2f%%', st.pctMid));
        end
    end

    %% ---- Trajectories: one figure per mouse, one subplot per day --------
    % Successful (green ROI entered) and unsuccessful runs overlaid.
    figure('Name', sprintf('%s trajectories', mouse), 'Color', 'w');
    nc = min(nS, 4);  nr = ceil(nS / nc);
    tl = tiledlayout(nr, nc, 'TileSpacing', 'compact');
    title(tl, sprintf('%s: trajectories (magenta = successful, gray = unsuccessful; o = start, x = return to red ROI)', ...
        mouse), 'Interpreter', 'none');
    xlabel(tl, 'X (cm)'); ylabel(tl, 'Y (cm)');
    for s = 1:nS
        nexttile; hold on;
        tr = trials{s};
        for pass = 1:2                                   % unsuccessful first, so successful runs sit on top
            for k = find([tr.success] == (pass == 2))
                xy = tr(k).xyCm;
                plot(xy(:,1), xy(:,2), '-', 'Color', [trajColors(pass,:) 0.4]);
                plot(xy(end,1), xy(end,2), 'x', 'Color', endColor, 'MarkerSize', 4);
            end
        end
        for k = 1:numel(tr)
            plot(tr(k).xyCm(1,1), tr(k).xyCm(1,2), 'o', 'MarkerEdgeColor', startColor, ...
                'MarkerFaceColor', startColor, 'MarkerSize', 2);
        end
        formatArena(roiRectsCm, roiColors, roiLineWidth, arenaCm, invertY, 8);
        title(sprintf('Day %d: %d/%d successful', s, nSucc(s), nRuns(s)));
    end

    %% ---- Example single trials (optional, see exampleTrials) ------------
    for e = find(strcmp(exampleTrials(:,1), mouse))'
        s = exampleTrials{e,2};  ids = exampleTrials{e,3};
        if s > nS || isempty(trials{s}), warning('%s: no trials for day %d', mouse, s); continue; end
        tr = trials{s};
        ids = ids(ids >= 1 & ids <= numel(tr));
        if isempty(ids), warning('%s day %d: trial numbers out of range (1-%d)', mouse, s, numel(tr)); continue; end

        figure('Name', sprintf('%s day %d example trials', mouse, s), 'Color', 'w');
        nc = min(numel(ids), 4);  nr = ceil(numel(ids) / nc);
        tl = tiledlayout(nr, nc, 'TileSpacing', 'compact');
        title(tl, sprintf('%s day %d (%s): example trials', mouse, s, sessions{s}), 'Interpreter', 'none');
        xlabel(tl, 'X (cm)'); ylabel(tl, 'Y (cm)');
        for k = ids(:)'
            nexttile; hold on;
            xy = tr(k).xyCm;
            plot(xy(:,1), xy(:,2), '-', 'Color', trialColor);
            plot(xy(1,1),   xy(1,2),   'o', 'MarkerEdgeColor', startColor, ...
                'MarkerFaceColor', startColor, 'MarkerSize', 4);
            plot(xy(end,1), xy(end,2), 'x', 'Color', endColor, 'LineWidth', 1.5, 'MarkerSize', 7);
            formatArena(roiRectsCm, roiColors, roiLineWidth, arenaCm, invertY, 8);
            if tr(k).success, res = 'successful'; else, res = 'unsuccessful'; end
            title(sprintf('Trial #%d (%.1f s, %s)', k, tr(k).duration, res), 'FontSize', 9);
        end
    end

    %% ---- Learning within day: all days overlaid, one figure per mouse ---
    % One distinct color per session. Regression statistics for each day are
    % printed to the command window.
    dayCmap = dayPalette(mod((1:max(nS, 2)) - 1, size(dayPalette, 1)) + 1, :);

    figure('Name', sprintf('%s learning within day', mouse), 'Color', 'w');
    tl = tiledlayout(2, 3, 'TileSpacing', 'compact');
    title(tl, sprintf('%s: learning within day, all sessions overlaid', mouse), 'Interpreter', 'none');

    nexttile; hold on;                                   % cumulative rewards (successful trials)
    for s = 1:nS
        tr = trials{s};
        if isempty(tr), continue; end
        tEnd = rewardT{s}(:)';
        stairs([0 tEnd sessDur(s)/60], [0:numel(tEnd) numel(tEnd)], 'Color', dayCmap(s,:), 'LineWidth', 2);
    end
    xlabel('Time in session (min)'); ylabel('Cumulative rewards (successful trials)'); box on;

    fprintf('Within-day regression of metric on trial number (%s)\n', mouse);
    for k = 1:size(metrics, 1)
        nexttile; hold on;
        for s = 1:nS
            tr = trials{s};
            if isempty(tr), continue; end
            lbl = plotRegression([tr.trial], [tr.(metrics{k,1})], metrics{k,3}, dayCmap(s,:));
            fprintf('  %-38s day %d: %s\n', metrics{k,2}, s, lbl);
        end
        xlabel('Trial number'); ylabel(metrics{k,2}); box on;
    end
    colormap(gca, dayCmap(1:nS,:));  clim([0.5 nS + 0.5]);
    cb = colorbar;  cb.Layout.Tile = 'east';
    cb.Ticks = 1:nS;  cb.Label.String = 'Session';

    %% ---- Per-day timing + running speed figure (optional) ---------------
    % Row 1: histograms of total trial duration, onset -> green ROI, green ROI
    % -> red ROI. Row 2: per-trial speed distributions (heat maps, rows =
    % trials) for the two epochs, and the pooled distributions.
    detailDays = 1:nS;
    if ~plotPerDayDetail, detailDays = []; end
    for s = detailDays
        tr = trials{s};
        if isempty(tr), continue; end

        figure('Name', sprintf('%s day %d timing and speed', mouse, s), 'Color', 'w');
        tl = tiledlayout(2, 3, 'TileSpacing', 'compact');
        title(tl, sprintf('%s day %d (%s): trial timing and running speed', ...
            mouse, s, sessions{s}), 'Interpreter', 'none');

        for p = 1:3
            nexttile;
            v = [tr.(timingPanels{p,1})];  v = v(~isnan(v));
            if isempty(v), title('no data'); continue; end
            histogram(v, 'BinWidth', timeBinWidth, 'FaceColor', [0.3 0.3 0.3]);
            xline(median(v), 'r--', sprintf('median %.1f s', median(v)));
            xlabel(timingPanels{p,2}); ylabel('Trials');
            title(sprintf('n=%d', numel(v)));
        end

        for e = 1:2
            M = speedMatrix(tr, epochFields{e}, speedEdges, speedMax);
            nexttile;
            imagesc(speedCenters, 1:numel(tr), M);
            axis xy; colormap(gca, flipud(gray)); cb = colorbar; cb.Label.String = 'Probability';
            xlabel('Speed (cm/s)'); ylabel('Trial');
            title(epochNames{e});
        end

        nexttile; hold on;
        for e = 1:2
            v = pooledSpeed(tr, epochFields{e}, speedMax);
            if isempty(v), continue; end
            histogram(v, speedEdges, 'Normalization', 'probability', 'DisplayStyle', 'stairs', ...
                'EdgeColor', epochColors(e,:), 'LineWidth', 2);
        end
        xlabel('Speed (cm/s)'); ylabel('Probability');
        legend(epochNames, 'Location', 'northeast', 'Box', 'off');
        title('All trials pooled'); box on;
    end

    %% ---- Timing + speed distributions: all days overlaid (optional) ------
    if plotTimingSpeedOverlay
        figure('Name', sprintf('%s timing and speed distributions', mouse), 'Color', 'w');
        tl = tiledlayout(2, 6, 'TileSpacing', 'compact');
        title(tl, sprintf('%s: trial timing and running speed, all sessions overlaid', mouse), ...
            'Interpreter', 'none');

        for p = 1:3
            nexttile(2*p - 1, [1 2]); hold on;
            allV = [];
            for s = 1:nS
                if isempty(trials{s}), continue; end
                v = [trials{s}.(timingPanels{p,1})];  v = v(~isnan(v));
                if isempty(v), continue; end
                allV = [allV v];                                         
                histogram(v, 'BinWidth', timeBinWidth, 'Normalization', 'probability', ...
                    'DisplayStyle', 'stairs', 'EdgeColor', dayCmap(s,:), 'LineWidth', 1.5);
            end
            if ~isempty(allV), xlim([0 max(quantile(allV, 0.99), 2*timeBinWidth)]); end
            xlabel(timingPanels{p,2}); ylabel('Probability'); box on;
        end

        for e = 1:2
            nexttile(6 + 3*(e-1) + 1, [1 3]); hold on;
            for s = 1:nS
                if isempty(trials{s}), continue; end
                v = pooledSpeed(trials{s}, epochFields{e}, speedMax);
                if isempty(v), continue; end
                histogram(v, speedEdges, 'Normalization', 'probability', 'DisplayStyle', 'stairs', ...
                    'EdgeColor', dayCmap(s,:), 'LineWidth', 1.5);
            end
            xlabel('Speed (cm/s)'); ylabel('Probability');
            title(epochNames{e}); box on;
        end
        colormap(gca, dayCmap(1:nS,:));  clim([0.5 nS + 0.5]);
        cb = colorbar;  cb.Layout.Tile = 'east';
        cb.Ticks = 1:nS;  cb.Label.String = 'Session';
    end

    %% ---- Running speed across days --------------------------------------
    % Per epoch (rows): heat map of the pooled speed distribution for each day,
    % median and IQR of speed per day, and the 95th percentile (peak speed).
    figure('Name', sprintf('%s speed across days', mouse), 'Color', 'w');
    tl = tiledlayout(2, 3, 'TileSpacing', 'compact');
    title(tl, sprintf('%s: running speed across days', mouse), 'Interpreter', 'none');

    for e = 1:2
        D = zeros(nS, numel(speedCenters));
        q = nan(nS, 3);  p95 = nan(nS, 1);
        for s = 1:nS
            if isempty(trials{s}), continue; end
            v = pooledSpeed(trials{s}, epochFields{e}, speedMax);
            if isempty(v), continue; end
            D(s,:) = histcounts(v, speedEdges, 'Normalization', 'probability');
            q(s,:) = quantile(v, [0.25 0.5 0.75]);
            p95(s) = quantile(v, 0.95);
        end

        nexttile;
        imagesc(speedCenters, 1:nS, D);
        axis xy; colormap(gca, flipud(gray)); cb = colorbar; cb.Label.String = 'Probability';
        yticks(1:nS); xlabel('Speed (cm/s)'); ylabel('Day');
        title([epochNames{e} ': distribution']);

        nexttile;
        errorbar(1:nS, q(:,2), q(:,2) - q(:,1), q(:,3) - q(:,2), '-o', ...
            'Color', epochColors(e,:), 'MarkerFaceColor', epochColors(e,:), 'LineWidth', 1.5);
        xlabel('Day'); ylabel('Speed (cm/s)'); xticks(1:nS); xlim([0.5 nS + 0.5]);
        title('Median and IQR (all frames)'); box on;

        nexttile;
        plot(1:nS, p95, '-o', 'Color', epochColors(e,:), ...
            'MarkerFaceColor', epochColors(e,:), 'LineWidth', 1.5);
        xlabel('Day'); ylabel('Speed (cm/s)'); xticks(1:nS); xlim([0.5 nS + 0.5]);
        title('95th percentile'); box on;
    end

    %% ---- Collect per-day summaries for the all-mice figure --------------
    % Median and IQR of each metric per day (rows = metrics).
    q25 = nan(size(metrics, 1), nS);  q50 = q25;  q75 = q25;
    for k = 1:size(metrics, 1)
        for s = 1:nS
            if isempty(trials{s}), continue; end
            y = [trials{s}.(metrics{k,1})];
            y = y(~isnan(y));
            if isempty(y), continue; end
            q = quantile(y, [0.25 0.5 0.75]);
            q25(k,s) = q(1);  q50(k,s) = q(2);  q75(k,s) = q(3);
        end
    end
    summ(m) = struct('mouse', mouse, 'nDays', nS, 'rewards', nRew, 'rewardHz', rewardHz, ...
        'pctSucc', pctSucc, 'q25', q25, 'q50', q50, 'q75', q75);          %#ok<SAGROW>

    %% ---- Save this mouse's figures --------------------------------------
    figs = setdiff(findall(0, 'type', 'figure'), figsBefore);
    [~, order] = sort([figs.Number]);
    figs = figs(order);                                  % creation order
    if saveFigs
        saveMouseFigures(figs, fullfile(saveDir, mouse), mouse, saveFormats, combinedPdf);
    end
    if closeAfterSave && saveFigs
        close(figs);
    end
end

%% ---- Learning across days: all mice in one figure -----------------------
% One color per mouse (legend). Timing / speed panels: median and IQR per day
% (mice are offset slightly along the x axis so the error bars do not overlap).
summ = summ(~arrayfun(@(x) isempty(x.mouse), summ));
nM = numel(summ);
if nM > 0
    mouseColors = dayPalette(mod((1:nM) - 1, size(dayPalette, 1)) + 1, :);
    maxDays = max([summ.nDays]);
    xoff = ((1:nM) - (nM + 1) / 2) * 0.08;

    figAll = figure('Name', 'All mice learning across days', 'Color', 'w');
    tl = tiledlayout(2, 4, 'TileSpacing', 'compact');
    title(tl, 'Learning across days, all mice (timing and speed: median, IQR)');

    simple = {'rewards',  'Rewards delivered',      'Rewards per day';
              'rewardHz', 'Reward rate (Hz)',       'Reward rate';
              'pctSucc',  'Successful trials (%)',  'Successful trials'};
    h = gobjects(1, nM);
    for p = 1:size(simple, 1)
        nexttile; hold on;
        for i = 1:nM
            hp = plot(1:summ(i).nDays, summ(i).(simple{p,1}), '-o', 'Color', mouseColors(i,:), ...
                'MarkerFaceColor', mouseColors(i,:), 'LineWidth', 1.5);
            if p == 1, h(i) = hp; end
        end
        xlabel('Day'); ylabel(simple{p,2}); title(simple{p,3});
        xticks(1:maxDays); xlim([0.5 maxDays + 0.5]); box on;
        if p == 3, ylim([0 100]); end
    end

    for k = 1:size(metrics, 1)
        nexttile; hold on;
        for i = 1:nM
            x = (1:summ(i).nDays) + xoff(i);
            errorbar(x, summ(i).q50(k,:), summ(i).q50(k,:) - summ(i).q25(k,:), ...
                summ(i).q75(k,:) - summ(i).q50(k,:), '-o', 'Color', mouseColors(i,:), ...
                'MarkerFaceColor', mouseColors(i,:), 'LineWidth', 1.5);
        end
        if metrics{k,3}, set(gca, 'YScale', 'log'); end
        xlabel('Day'); ylabel(metrics{k,2}); xticks(1:maxDays); xlim([0.5 maxDays + 0.5]);
        box on;
    end

    lgd = legend(h, {summ.mouse}, 'Interpreter', 'none', 'Box', 'off');
    lgd.Layout.Tile = 'east';

    if saveFigs
        saveMouseFigures(figAll, fullfile(saveDir, 'all_mice'), 'all_mice', saveFormats, combinedPdf);
    end
end

%% ---- Local functions ----------------------------------------------------
function st = dropoutStats(T)
% Dropout statistics on the raw data. Leading untracked frames are excluded;
% episodes are runs of consecutive mid-recording untracked frames.
    tracked = T.Tracked;
    first   = find(tracked, 1, 'first');
    if isempty(first), first = numel(tracked) + 1; end

    mid = ~tracked;  mid(1:first-1) = false;

    d       = diff([0; mid; 0]);
    epStart = find(d == 1);
    epLen   = find(d == -1) - epStart;

    st = struct('nFrames', height(T), 'leading', first - 1, ...
        'midFrames', sum(mid), 'pctMid', 100 * sum(mid) / height(T), ...
        'nEpisodes', numel(epLen), 'epStart', epStart, 'epLen', epLen);
end

function T = cleanTracking(T, cfg)
% Adds T.Xs, T.Ys (px): positions with dropouts (Tracked = false or x = y = -1)
% linearly interpolated and then smoothed with a Savitzky-Golay filter.
% Leading and trailing untracked frames are ignored (Xs = Ys = NaN there).
    bad   = ~T.Tracked | (T.X == -1 & T.Y == -1);
    first = find(~bad, 1, 'first');
    last  = find(~bad, 1, 'last');
    T.Xs  = nan(height(T), 1);
    T.Ys  = nan(height(T), 1);
    if isempty(first), return; end

    idx = (first:last)';
    t   = T.Timestamp(idx);
    x   = T.X(idx);  y = T.Y(idx);
    x(bad(idx)) = NaN;  y(bad(idx)) = NaN;
    x = fillmissing(x, 'linear', 'SamplePoints', t);
    y = fillmissing(y, 'linear', 'SamplePoints', t);

    % Odd frame count for the requested window (must exceed the polynomial order)
    n = round(cfg.sgolayWindowS / median(diff(T.Timestamp)));
    n = max(n, cfg.sgolayOrder + 2);
    if mod(n, 2) == 0, n = n + 1; end
    if numel(x) > n
        x = sgolayfilt(x, cfg.sgolayOrder, n);
        y = sgolayfilt(y, cfg.sgolayOrder, n);
    end
    T.Xs(idx) = x;
    T.Ys(idx) = y;
end

function tr = parseTrials(T, roiRects, cfg, ev)
% One struct element per run from the red ROI (ROI2) back to the red ROI,
% using the cleaned positions T.Xs / T.Ys. A run starts at the last frame
% inside the red ROI before the mouse leaves it and ends at the first frame
% back inside. It is successful if a reward was delivered during the run
% (ev.rewardFrames, from session_events.csv). Green entries that did not
% arm / trigger a reward (task not armed after a reward until the IR beam is
% cleared) are ignored. The epoch split is the armed GreenEntry (ev.greenFrames)
% that preceded the reward.
%   .trial, .success, .nRewards, .startTime, .endTime, .duration, .time
%   .x, .y (px), .xyCm (N x 2, cm), .insideGreen
%   .tStartToGreen, .tGreenToRed (NaN if not successful)
%   .speed (cm/s per frame), .speedStartToGreen, .speedGreenToRed
%   .medSpeedStartToGreen, .medSpeedGreenToRed
    inRed   = insideRect(T.Xs, T.Ys, roiRects(2,:));
    inGreen = insideRect(T.Xs, T.Ys, roiRects(1,:));
    valid   = ~isnan(T.Xs);
    rewRows   = frameRows(T.Frame, ev.rewardFrames);
    greenRows = frameRows(T.Frame, ev.greenFrames);

    % Exits from the red ROI
    leaveIdx = find(inRed(1:end-1) & ~inRed(2:end) & valid(2:end));

    tr = struct('trial', {}, 'success', {}, 'nRewards', {}, 'startFrame', {}, 'endFrame', {}, ...
        'startTime', {}, 'endTime', {}, 'duration', {}, 'time', {}, 'x', {}, 'y', {}, ...
        'xyCm', {}, 'insideGreen', {}, 'tStartToGreen', {}, 'tGreenToRed', {}, ...
        'speed', {}, 'speedStartToGreen', {}, 'speedGreenToRed', {}, ...
        'medSpeedStartToGreen', {}, 'medSpeedGreenToRed', {});

    for k = 1:numel(leaveIdx)
        i0 = leaveIdx(k);
        i1 = i0 + find(inRed(i0+1:end), 1, 'first');
        if isempty(i1), break; end                       % unfinished last run
        if T.Timestamp(i1) - T.Timestamp(i0) < cfg.minRunS, continue; end

        r = i0:i1;
        n = numel(tr) + 1;
        tr(n).trial      = n;
        tr(n).startFrame = T.Frame(i0);
        tr(n).endFrame   = T.Frame(i1);
        tr(n).startTime  = T.Timestamp(i0);
        tr(n).endTime    = T.Timestamp(i1);
        tr(n).duration   = T.Timestamp(i1) - T.Timestamp(i0);
        tr(n).time       = T.Timestamp(r) - T.Timestamp(i0);
        tr(n).x          = T.Xs(r);
        tr(n).y          = T.Ys(r);
        tr(n).xyCm       = [tr(n).x tr(n).y] * cfg.cmPerPx;
        tr(n).insideGreen = inGreen(r);

        % Running speed (cm/s) per frame from the smoothed positions
        tr(n).speed = [NaN; hypot(diff(tr(n).xyCm(:,1)), diff(tr(n).xyCm(:,2))) ./ diff(tr(n).time)];

        % Success = reward delivered during the run. Epochs are split at the
        % armed green entry that led to the (first) reward.
        rr = rewRows(rewRows >= i0 & rewRows <= i1);
        tr(n).nRewards = numel(rr);
        tr(n).success  = ~isempty(rr);
        g = [];
        if tr(n).success
            gr = greenRows(greenRows <= rr(1));
            if isempty(gr), g = 1; else, g = min(max(gr(end) - i0 + 1, 1), numel(r)); end
        end
        if isempty(g)
            tr(n).tStartToGreen = NaN;
            tr(n).tGreenToRed   = NaN;
            tr(n).speedStartToGreen    = [];
            tr(n).speedGreenToRed      = [];
            tr(n).medSpeedStartToGreen = NaN;
            tr(n).medSpeedGreenToRed   = NaN;
        else
            tr(n).tStartToGreen = tr(n).time(g);
            tr(n).tGreenToRed   = tr(n).duration - tr(n).time(g);
            tr(n).speedStartToGreen    = tr(n).speed(1:g);
            tr(n).speedGreenToRed      = tr(n).speed(g+1:end);
            tr(n).medSpeedStartToGreen = median(tr(n).speedStartToGreen, 'omitnan');
            tr(n).medSpeedGreenToRed   = median(tr(n).speedGreenToRed,   'omitnan');
        end
    end
end

function rows = frameRows(frames, f)
% Row index in the tracking table of each frame number in f (the last row whose
% Frame is <= f; 1 if f precedes the first frame).
    rows = discretize(f(:), [frames(:); Inf]);
    rows(isnan(rows)) = 1;
end

function [trackPath, eventsPath] = sessionFiles(folder, trackFile, eventsFile)
% Tracking and event files of the (newest) session in a day folder. Files are named
% <name>_<yyyymmdd>_<HHMMSS>.<ext>; older sessions have the plain <name>.<ext>.
% Returns '' if the folder has no tracking file.
[~, tb, te] = fileparts(trackFile);
[~, eb, ee] = fileparts(eventsFile);
trackPath = '';
eventsPath = '';
d = dir(fullfile(folder, [tb '_????????_??????' te]));   % excludes *_updated files
if ~isempty(d)
    names = sort({d.name});
    if numel(names) > 1
        fprintf('  %s: %d sessions in this folder, using the newest (%s)\n', folder, numel(names), names{end});
    end
    name = names{end};
    stamp = name(numel(tb)+1 : end-numel(te));          % _yyyymmdd_HHMMSS
    trackPath  = fullfile(folder, name);
    eventsPath = fullfile(folder, [eb stamp ee]);
elseif isfile(fullfile(folder, trackFile))
    trackPath  = fullfile(folder, trackFile);
    eventsPath = fullfile(folder, eventsFile);
end
end

function ev = readEvents(file)
% Reads session_events.csv. Returns frame numbers of
%   .greenFrames   armed green ROI entries (GreenEntry)
%   .rewardFrames  rewards delivered (RewardState -> WAIT_FOR_IR_BREAK, logged
%                  right after the RewardDelivered event)
%   .nRewardEvents number of RewardDelivered rows (consistency check)
    if ~isfile(file), error('Missing event log: %s', file); end
    E = readtable(file, 'TextType', 'string', 'Delimiter', ',');
    details = fillmissing(string(E.Details), 'constant', "");
    frame = str2double(regexp(details, '(?<=Frame=)\d+', 'match', 'once'));
    isReward = E.Event == "RewardState" & startsWith(details, "WAIT_FOR_IR_BREAK");
    ev.greenFrames   = frame(E.Event == "GreenEntry");
    ev.rewardFrames  = frame(isReward);
    ev.nRewardEvents = sum(E.Event == "RewardDelivered");
    if ev.nRewardEvents ~= numel(ev.rewardFrames)
        warning('%s: %d RewardDelivered events but %d reward states', file, ev.nRewardEvents, numel(ev.rewardFrames));
    end
end

function in = insideRect(x, y, rect)
% True where (x, y) lies inside rect = [X Y W H] (false for NaN).
    in = x >= rect(1) & x <= rect(1) + rect(3) & y >= rect(2) & y <= rect(2) + rect(4);
end

function saveMouseFigures(figs, outDir, mouse, formats, combinedPdf)
% Save each figure in the requested formats ('png', 'pdf', 'fig') and,
% optionally, append all of them to one multi-page PDF for the mouse.
    if ~isfolder(outDir), mkdir(outDir); end
    combined = fullfile(outDir, [mouse '_all_figures.pdf']);
    if combinedPdf && isfile(combined), delete(combined); end
    for i = 1:numel(figs)
        base = fullfile(outDir, sprintf('%02d_%s', i, regexprep(figs(i).Name, '[^\w\-]+', '_')));
        if ismember('png', formats), exportgraphics(figs(i), [base '.png'], 'Resolution', 200); end
        if ismember('pdf', formats), exportgraphics(figs(i), [base '.pdf'], 'ContentType', 'vector'); end
        if ismember('fig', formats), savefig(figs(i), [base '.fig']); end
        if combinedPdf, exportgraphics(figs(i), combined, 'Append', true, 'ContentType', 'image', 'Resolution', 150); end
    end
    fprintf('Saved %d figures for %s to %s\n', numel(figs), mouse, outDir);
end

function v = pooledSpeed(tr, field, speedMax)
% All speeds (cm/s) of one epoch across trials, NaNs removed, capped at speedMax.
    v = vertcat(tr.(field));
    v = min(v(~isnan(v)), speedMax - eps);
end

function M = speedMatrix(tr, field, edges, speedMax)
% Trials x speed-bin matrix of probabilities for one epoch.
    M = zeros(numel(tr), numel(edges) - 1);
    for k = 1:numel(tr)
        v = tr(k).(field);
        v = min(v(~isnan(v)), speedMax - eps);
        if ~isempty(v), M(k,:) = histcounts(v, edges, 'Normalization', 'probability'); end
    end
end

function formatArena(roiRectsCm, roiColors, roiLineWidth, arenaCm, invertY, fontSize)
% Draw ROI boxes and set the arena axes on the current axes.
    for r = 1:size(roiRectsCm, 1)
        rectangle('Position', roiRectsCm(r,:), 'EdgeColor', roiColors(r,:), ...
            'LineWidth', roiLineWidth);
    end
    axis equal; box on;
    xlim([0 arenaCm(1)]); ylim([0 arenaCm(2)]);
    if invertY, set(gca, 'YDir', 'reverse'); end
    set(gca, 'FontSize', fontSize);
end

function lbl = plotRegression(x, y, useLog, color)
% Scatter of y vs x with a least-squares line. Log metrics are regressed on
% log10(y). Returns a label with slope, Pearson r and p.
    ok = ~isnan(y) & (~useLog | y > 0);
    x = x(ok);  y = y(ok);
    plot(x, y, 'o', 'Color', color, 'MarkerSize', 4);
    if useLog, set(gca, 'YScale', 'log'); end
    if numel(x) < 3, lbl = sprintf('n=%d (<3, no fit)', numel(x)); return; end
    yf = y;  if useLog, yf = log10(y); end
    p = polyfit(x, yf, 1);
    [R, P] = corrcoef(x, yf);
    xx = linspace(min(x), max(x), 50);
    yy = polyval(p, xx);  if useLog, yy = 10.^yy; end
    plot(xx, yy, '-', 'Color', color, 'LineWidth', 2);
    lbl = sprintf('slope %+.3g, r=%.2f, p=%.2g (n=%d)', p(1), R(1,2), P(1,2), numel(x));
end
