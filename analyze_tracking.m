%% analyze_tracking.m
% Author - Aamir Abbasi
% Dropout statistics, per-trial parsing and trajectory plots for ForagingGUI
% tracking.csv files.
%
% Trial definition: begins when RewardState enters WAIT_FOR_GREEN and ends
% at the first IR break (first frame of WAIT_FOR_IR_CLEAR after it).

clear; clc; close all;
set(0, 'DefaultFigureWindowStyle', 'normal');

% ---- Settings -----------------------------------------------------------
dataRoot   = 'C:\Users\aabbas68\ForagingGUI\Data';   % folder holding session folders
sessions   = {'20261202_121710', '20261202_153445'}; % session folder names
trackFile  = 'tracking.csv';                         % file name inside each session
longDropFrames = 30;                                 % "long" dropout threshold (frames)
invertY    = true;                                   % camera coordinates: y grows downward

% ROIs drawn as boxes on the trajectory plots: [X Y Width Height] in px
roiNames = {'ROI1', 'ROI2'};
roiRects = [832  549  282  367;     % ROI1
            612 1253  208  179];    % ROI2

% Pixel -> cm calibration from the green ROI (ROI1) real size [width height]
greenRoiCm = [14 18];
cmPerPx    = mean(greenRoiCm ./ roiRects(1, 3:4));   % one isotropic scale (~0.049 cm/px)
roiRectsCm = roiRects * cmPerPx;                     % ROI boxes in cm
arenaCm    = [75 75];                                % axis extent of all trajectory plots [X Y] (cm)
roiColors = [0 0.8 0;               % ROI1 green
             1 0   0];              % ROI2 red
roiLineWidth = 3;
trajCmapEnds = [0 0 0.6;            % trajectory colormap: first trial dark blue
                0.4 0.9 1];         %                      last trial light cyan
startColor = [0 0 0];               % trial start marker (black)
endColor   = [1 0 1];               % trial end / IR break marker (magenta)

% Running speed (cm/s) and learning regression
speedSmoothS   = 0.1;                % position smoothing window before differencing (s)
speedMax       = 40;                 % upper edge of speed histograms (cm/s)
speedBinWidth  = 1;                  % speed histogram bin width (cm/s)
epochColors    = [0.2 0.4 0.8;       % start -> green ROI
                  0.6 0.2 0.7];      % green ROI -> IR break
mouseColors    = [0 0.45 0.74;       % one color per session / mouse
                  0.93 0.55 0.1];

stateGreen   = 'WAIT_FOR_GREEN';
stateIRBreak = 'WAIT_FOR_IR_BREAK';
stateIRClear = 'WAIT_FOR_IR_CLEAR';

%% ---- Load + dropout statistics -----------------------------------------
nS = numel(sessions);
data  = cell(1, nS);
stats = struct('session', sessions, 'nFrames', [], 'leading', [], ...
    'midFrames', [], 'pctMid', [], 'nEpisodes', [], ...
    'epStart', [], 'epLen', []);

for s = 1:nS
    f = fullfile(dataRoot, sessions{s}, trackFile);
    T = readtable(f, 'TextType', 'string');
    if ~islogical(T.Tracked)
        T.Tracked = strcmpi(string(T.Tracked), "true");
    end
    data{s} = T;

    tracked = T.Tracked;
    first   = find(tracked, 1, 'first');
    if isempty(first), first = numel(tracked) + 1; end

    mid = ~tracked;  mid(1:first-1) = false;      % exclude leading untracked

    % Episodes = runs of consecutive mid-recording untracked frames
    d       = diff([0; mid; 0]);
    epStart = find(d == 1);
    epLen   = find(d == -1) - epStart;

    stats(s).nFrames   = height(T);
    stats(s).leading   = first - 1;
    stats(s).midFrames = sum(mid);
    stats(s).pctMid    = 100 * sum(mid) / height(T);
    stats(s).nEpisodes = numel(epLen);
    stats(s).epStart   = epStart;
    stats(s).epLen     = epLen;

    fprintf('%s: %d frames, leading=%d, mid dropouts=%d (%.2f%%), episodes=%d, single=%d, >%d=%d, longest=%d\n', ...
        sessions{s}, height(T), first-1, sum(mid), stats(s).pctMid, numel(epLen), ...
        sum(epLen == 1), longDropFrames, sum(epLen > longDropFrames), max([epLen; 0]));
end

%% ---- Plot dropout statistics -------------------------------------------
figure('Name', 'Dropout statistics', 'Color', 'w');
tiledlayout(3, nS, 'TileSpacing', 'compact');

for s = 1:nS
    T = data{s};  st = stats(s);

    % 1) Episode length histogram
    nexttile(s);
    histogram(st.epLen, 'BinMethod', 'integers');
    set(gca, 'YScale', 'log');
    xlabel('Dropout length (frames)'); ylabel('Episodes');
    title(sprintf('%s: %d episodes', sessions{s}, st.nEpisodes), 'Interpreter', 'none');

    % 2) Dropout timeline (episode start time vs length)
    nexttile(nS + s);
    t0 = T.Timestamp(st.epStart);
    stem(t0 / 60, st.epLen, 'Marker', 'none');
    yline(longDropFrames, 'r--');
    xlabel('Time (min)'); ylabel('Length (frames)');
    title('Dropout timeline');

    % 3) Dropout fraction per minute
    nexttile(2*nS + s);
    mins = floor(T.Timestamp / 60) + 1;
    lost = ~T.Tracked;  lost(1:st.leading) = false;
    pct  = 100 * accumarray(mins, lost, [], @mean);
    bar(0:numel(pct)-1, pct, 1);
    xlabel('Time (min)'); ylabel('% frames lost');
    title(sprintf('Mid-recording dropouts: %.2f%%', st.pctMid));
end

%% ---- Parse trials -------------------------------------------------------
% trials{s} is a struct array, one element per completed trial:
%   .trial, .startFrame, .endFrame, .startTime, .endTime, .duration
%   .frame, .time, .x, .y, .tracked   (all frames in the trial)
%   .xyTracked                        (N x 2 px, tracked frames only)
%   .xyCm                             (same, in cm)
trials = cell(1, nS);

for s = 1:nS
    T = data{s};
    state = string(T.RewardState);

    % Trial start: transition into WAIT_FOR_GREEN (frame 1 counts)
    isGreen   = state == stateGreen;
    startIdx  = find(isGreen & [true; ~isGreen(1:end-1)]);

    % Trial end: first frame of WAIT_FOR_IR_CLEAR (the first IR break)
    isClear   = state == stateIRClear;
    clearIdx  = find(isClear & [false; ~isClear(1:end-1)]);

    inGreen = T.InsideROI1;                          % ROI1 = green ROI
    if ~islogical(inGreen), inGreen = strcmpi(string(inGreen), "true"); end

    tr = struct('trial', {}, 'startFrame', {}, 'endFrame', {}, 'startTime', {}, ...
        'endTime', {}, 'duration', {}, 'frame', {}, 'time', {}, 'x', {}, 'y', {}, ...
        'tracked', {}, 'xyTracked', {}, 'xyCm', {}, 'insideGreen', {}, ...
        'tStartToGreen', {}, 'tGreenToIR', {}, 'speed', {}, ...
        'speedStartToGreen', {}, 'speedGreenToIR', {}, ...
        'medSpeedStartToGreen', {}, 'medSpeedGreenToIR', {});

    % Frames used to smooth positions before computing speed
    smoothFrames = max(1, round(speedSmoothS / median(diff(T.Timestamp(1:min(end, 20000))))));

    for k = 1:numel(startIdx)
        i0 = startIdx(k);
        i1 = clearIdx(find(clearIdx > i0, 1, 'first'));
        if isempty(i1), continue; end                    % unfinished last trial
        % ignore if another WAIT_FOR_GREEN start occurs before this end
        if k < numel(startIdx) && startIdx(k+1) < i1, continue; end

        r = i0:i1;
        n = numel(tr) + 1;
        tr(n).trial      = n;
        tr(n).startFrame = T.Frame(i0);
        tr(n).endFrame   = T.Frame(i1);
        tr(n).startTime  = T.Timestamp(i0);
        tr(n).endTime    = T.Timestamp(i1);
        tr(n).duration   = T.Timestamp(i1) - T.Timestamp(i0);
        tr(n).frame      = T.Frame(r);
        tr(n).time       = T.Timestamp(r) - T.Timestamp(i0);
        tr(n).x          = T.X(r);
        tr(n).y          = T.Y(r);
        tr(n).tracked    = T.Tracked(r);
        tr(n).xyTracked  = [T.X(r(T.Tracked(r))), T.Y(r(T.Tracked(r)))];
        tr(n).xyCm       = tr(n).xyTracked * cmPerPx;
        tr(n).insideGreen = inGreen(r);

        % Epochs: trial start -> first green entry -> first IR break (NaN if
        % the green ROI was never entered during the trial)
        g = find(inGreen(r), 1, 'first');
        if isempty(g)
            tr(n).tStartToGreen = NaN;
            tr(n).tGreenToIR    = NaN;
        else
            tr(n).tStartToGreen = tr(n).time(g);
            tr(n).tGreenToIR    = tr(n).duration - tr(n).time(g);
        end

        % Running speed (cm/s) per frame, split at the first green entry.
        % Dropout frames give NaN, not -1 positions.
        tr(n).speed = frameSpeed(tr(n).x, tr(n).y, tr(n).tracked, ...
            tr(n).time, cmPerPx, smoothFrames);
        if isempty(g)
            tr(n).speedStartToGreen = [];
            tr(n).speedGreenToIR    = [];
        else
            tr(n).speedStartToGreen = tr(n).speed(1:g);
            tr(n).speedGreenToIR    = tr(n).speed(g+1:end);
        end
        tr(n).medSpeedStartToGreen = median(tr(n).speedStartToGreen, 'omitnan');
        tr(n).medSpeedGreenToIR    = median(tr(n).speedGreenToIR,    'omitnan');
        if isempty(tr(n).medSpeedStartToGreen), tr(n).medSpeedStartToGreen = NaN; end
        if isempty(tr(n).medSpeedGreenToIR),    tr(n).medSpeedGreenToIR    = NaN; end
    end
    trials{s} = tr;
    fprintf('%s: %d trials parsed (median duration %.1f s)\n', ...
        sessions{s}, numel(tr), median([tr.duration]));
end

%% ---- Plot trial timing histograms ---------------------------------------
% Per session: total trial duration, trial start -> first green ROI entry,
% and first green ROI entry -> first IR beam break.
binWidth = 1;                                         % histogram bin width (s)

figure('Name', 'Trial timing', 'Color', 'w');
tiledlayout(3, nS, 'TileSpacing', 'compact');
panels = {'duration',      'Total trial duration (s)';
          'tStartToGreen', 'Trial start to first green ROI entry (s)';
          'tGreenToIR',    'First green ROI entry to first IR break (s)'};

for p = 1:size(panels, 1)
    for s = 1:nS
        nexttile((p-1)*nS + s);
        v = [trials{s}.(panels{p,1})];
        v = v(~isnan(v));
        if isempty(v), title('no data'); continue; end
        histogram(v, 'BinWidth', binWidth, 'FaceColor', [0.3 0.3 0.3]);
        xline(median(v), 'r--', sprintf('median %.1f s', median(v)));
        xlabel(panels{p,2}); ylabel('Trials');
        title(sprintf('%s (n=%d)', sessions{s}, numel(v)), 'Interpreter', 'none');
    end
end

%% ---- Plot trajectories --------------------------------------------------
% One figure per session: all trials overlaid, colored by trial number.
for s = 1:nS
    tr = trials{s};
    if isempty(tr), continue; end

    figure('Name', ['Trajectories ' sessions{s}], 'Color', 'w');
    cmap = interp1([1 2], trajCmapEnds, linspace(1, 2, numel(tr)));
    hold on;
    for k = 1:numel(tr)
        xy = tr(k).xyCm;
        if isempty(xy), continue; end
        plot(xy(:,1), xy(:,2), '-', 'Color', [cmap(k,:) 0.6]);
        plot(xy(1,1),   xy(1,2),   'o', 'MarkerEdgeColor', startColor, ...
            'MarkerFaceColor', startColor, 'MarkerSize', 4);                    % start
        plot(xy(end,1), xy(end,2), 'x', 'Color', endColor, ...
            'LineWidth', 1.5, 'MarkerSize', 7);                                 % end (IR break)
    end
    for r = 1:size(roiRectsCm, 1)
        rectangle('Position', roiRectsCm(r,:), 'EdgeColor', roiColors(r,:), ...
            'LineWidth', roiLineWidth);
        text(roiRectsCm(r,1) + 0.25, roiRectsCm(r,2) + 0.25, roiNames{r}, ...
            'Color', roiColors(r,:), 'FontWeight', 'bold', ...
            'VerticalAlignment', 'top');
    end
    axis equal; box on;
    xlim([0 arenaCm(1)]); ylim([0 arenaCm(2)]);
    if invertY, set(gca, 'YDir', 'reverse'); end
    colormap(cmap); cb = colorbar; clim([1 max(2, numel(tr))]); cb.Label.String = 'Trial';
    xlabel('X (cm)'); ylabel('Y (cm)');
    title(sprintf('%s: %d trials (o = start, x = IR break)', sessions{s}, numel(tr)), ...
        'Interpreter', 'none');

    % Small multiples: each trial in its own panel (first 36)
    figure('Name', ['Trials ' sessions{s}], 'Color', 'w');
    nShow = min(numel(tr), 36);
    nc = ceil(sqrt(nShow));  nr = ceil(nShow / nc);
    tl = tiledlayout(nr, nc, 'TileSpacing', 'tight');
    xlabel(tl, 'X (cm)'); ylabel(tl, 'Y (cm)');
    for k = 1:nShow
        nexttile; hold on;
        xy = tr(k).xyCm;
        if ~isempty(xy)
            plot(xy(:,1), xy(:,2), 'k-');
            plot(xy(1,1),   xy(1,2),   'o', 'MarkerEdgeColor', startColor, ...
                'MarkerFaceColor', startColor, 'MarkerSize', 3);
            plot(xy(end,1), xy(end,2), 'x', 'Color', endColor, 'LineWidth', 1.5);
        end
        for r = 1:size(roiRectsCm, 1)
            rectangle('Position', roiRectsCm(r,:), 'EdgeColor', roiColors(r,:), ...
                'LineWidth', roiLineWidth);
        end
        axis equal; box on;
        xlim([0 arenaCm(1)]); ylim([0 arenaCm(2)]);
        if invertY, set(gca, 'YDir', 'reverse'); end
        set(gca, 'FontSize', 6);          % tick labels now in cm
        title(sprintf('#%d (%.1fs)', k, tr(k).duration), 'FontSize', 8);
    end
end

%% ---- Plot running speed distributions -----------------------------------
% Per session: for each trial, the distribution of running speed (cm/s)
% (1) from trial onset to first green ROI entry, (2) from green ROI entry to
% the first IR break. Rows of the heat maps are trials; the bottom row pools
% all trials.
edges   = 0:speedBinWidth:speedMax;
centers = edges(1:end-1) + speedBinWidth/2;
fields  = {'speedStartToGreen', 'speedGreenToIR'};
epochNames = {'Trial onset to green ROI', 'Green ROI to IR break'};

figure('Name', 'Running speed distributions', 'Color', 'w');
tiledlayout(3, nS, 'TileSpacing', 'compact');

for s = 1:nS
    tr = trials{s};
    for e = 1:2
        % trials x speed-bin matrix of probabilities
        M = zeros(numel(tr), numel(centers));
        for k = 1:numel(tr)
            v = tr(k).(fields{e});
            v = min(v(~isnan(v)), speedMax - eps);
            if ~isempty(v), M(k,:) = histcounts(v, edges, 'Normalization', 'probability'); end
        end
        nexttile((e-1)*nS + s);
        imagesc(centers, 1:numel(tr), M);
        axis xy; colormap(gca, flipud(gray)); cb = colorbar; cb.Label.String = 'Probability';
        xlabel('Speed (cm/s)'); ylabel('Trial');
        title(sprintf('%s: %s', sessions{s}, epochNames{e}), 'Interpreter', 'none');
    end

    % Pooled distributions for the two epochs
    nexttile(2*nS + s); hold on;
    for e = 1:2
        v = vertcat(tr.(fields{e}));
        v = min(v(~isnan(v)), speedMax - eps);
        histogram(v, edges, 'Normalization', 'probability', 'DisplayStyle', 'stairs', ...
            'EdgeColor', epochColors(e,:), 'LineWidth', 2);
    end
    xlabel('Speed (cm/s)'); ylabel('Probability');
    legend(epochNames, 'Location', 'northeast', 'Box', 'off');
    title(sprintf('%s: all trials pooled', sessions{s}), 'Interpreter', 'none');
end

%% ---- Learning regression across mice ------------------------------------
% Trial number vs timing and speed, one color per session (mouse), with a
% least-squares line per mouse. Times are regressed on log10 (heavy-tailed);
% slope, r and p (Pearson, via corrcoef) are given in the legend.
metrics = { ...
    'duration',             'Total trial duration (s)',          true;
    'tStartToGreen',        'Trial onset to green ROI (s)',      true;
    'tGreenToIR',           'Green ROI to IR break (s)',         true;
    'medSpeedStartToGreen', 'Median speed, onset to green (cm/s)', false;
    'medSpeedGreenToIR',    'Median speed, green to IR (cm/s)',  false};

figure('Name', 'Learning regression', 'Color', 'w');
tiledlayout(2, 3, 'TileSpacing', 'compact');

for m = 1:size(metrics, 1)
    nexttile; hold on;
    useLog = metrics{m,3};
    h = gobjects(1, nS);  labels = cell(1, nS);
    for s = 1:nS
        x = [trials{s}.trial];
        y = [trials{s}.(metrics{m,1})];
        ok = ~isnan(y) & (~useLog | y > 0);
        x = x(ok);  y = y(ok);
        plot(x, y, 'o', 'Color', mouseColors(s,:), 'MarkerSize', 4);
        if numel(x) < 3, labels{s} = sprintf('%s: n<3', sessions{s}); h(s) = plot(NaN, NaN, '-', 'Color', mouseColors(s,:)); continue; end
        yf = y;  if useLog, yf = log10(y); end
        p = polyfit(x, yf, 1);
        [R, P] = corrcoef(x, yf);
        xx = linspace(min(x), max(x), 50);
        yy = polyval(p, xx);  if useLog, yy = 10.^yy; end
        h(s) = plot(xx, yy, '-', 'Color', mouseColors(s,:), 'LineWidth', 2);
        labels{s} = sprintf('%s: slope %+.3g, r=%.2f, p=%.2g', sessions{s}, p(1), R(1,2), P(1,2));
    end
    if useLog, set(gca, 'YScale', 'log'); end
    xlabel('Trial number'); ylabel(metrics{m,2});
    legend(h, labels, 'Location', 'best', 'Box', 'off', 'FontSize', 7, 'Interpreter', 'none');
    box on;
end

%% ---- Local functions ----------------------------------------------------
function v = frameSpeed(xPx, yPx, tracked, t, cmPerPx, smoothFrames)
% Running speed (cm/s) for every frame of a trial. Positions are converted
% to cm, untracked frames (x = y = -1) become NaN, positions are smoothed
% with a moving mean, then differenced between consecutive frames. Frames
% next to a dropout have no speed (NaN). v(1) is NaN.
    x = xPx(:) * cmPerPx;  y = yPx(:) * cmPerPx;
    x(~tracked) = NaN;     y(~tracked) = NaN;
    xs = movmean(x, smoothFrames, 'omitnan');  xs(~tracked) = NaN;
    ys = movmean(y, smoothFrames, 'omitnan');  ys(~tracked) = NaN;
    v = [NaN; hypot(diff(xs), diff(ys)) ./ diff(t(:))];
end