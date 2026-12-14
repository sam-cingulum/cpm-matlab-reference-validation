function v1436_preflight(root)
% V1435's preflight with mean added to the toolbox/matlab list (V1436's plain items call it).
% Collect-all preflight (V1440 run 2's pattern, public 0018c3b7): print which() for every function the kit calls and
% fail once with the full list. With the Bioinformatics Toolbox on the path, corr, robustfit and nanmean must resolve
% under toolbox/stats and randperm, sum and mean under toolbox/matlab (lead ruling (a), 15 Dec 2026); every other MATLAB
% function under matlabroot or built-in; Yale's three functions and the kit's own under this folder.
bad={};
expected={'corr','stats';'robustfit','stats';'nanmean','stats';'randperm','matlab';'sum','matlab';'mean','matlab'};
for i=1:size(expected,1)
    name=expected{i,1};
    w=which(name); fprintf('which %s: %s\n',name,w);
    p=w;
    if startsWith(p,'built-in (') && endsWith(p,')'); p=p(11:end-1); end
    want=fullfile(matlabroot,'toolbox',expected{i,2},filesep);
    if ~startsWith(p,want); bad{end+1}=sprintf('%s (which: "%s", expected under %s)',name,w,want); end %#ok<AGROW>
end
for fn={'mean','rng','rand','setdiff','floor','qr','mldivide','evalc','lastwarn','warning','num2hex','hex2num', ...
        'typecast','fread','fopen','fclose','jsondecode','jsonencode','fileread','strsplit','str2double','cellstr', ...
        'reshape','isequal','cellfun','regexp','onCleanup','isfolder','isfile','mkdir','rmdir','delete','dir'}
    w=which(fn{1}); fprintf('which %s: %s\n',fn{1},w);
    if ~(startsWith(w,matlabroot)||contains(w,'built-in')); bad{end+1}=sprintf('%s (which: "%s")',fn{1},w); end %#ok<AGROW>
end
for fn={'cpm_cv','cpm_train','cpm_test','capture_direct_cv','capture_repeat','probe_primitives'}
    w=which(fn{1}); fprintf('which %s: %s\n',fn{1},w);
    if ~strcmp(w,fullfile(root,[fn{1},'.m'])); bad{end+1}=sprintf('%s (which: "%s")',fn{1},w); end %#ok<AGROW>
end
assert(isempty(bad),'missing or shadowed: %s',strjoin(bad,', '));
end
