function probe_primitives(input_dir, output_file)
% V1436 part A (disclosed lane-rule probe, reference only, certifies nothing). V1435's probe_primitives.m; the only
% changes are the schema name and the recorded-only 'plain' kind.
%   corr            [r,p] = corr(x', y), x edges x subjects, y a column (as cpm_train calls it)
%   corr_robustfit  the same corr, then [b,stats] = robustfit(x(1,:), y') (cpm_train's row-vector call)
%   omitnan         v taken as cpm_train takes it, X(pmask>0, 1), then sum(..,'omitnan'), nanmean, mean(..,'omitnan')
%                   and plain sum; the same four on v directly
%   plain           v with no NaN, taken the same way, then plain sum and mean; the same two on v directly
% Every input word is echoed after fread and typecast. Each item runs inside try/catch: an error is a recorded
% outcome, never the end of the job.
metadata = jsondecode(fileread(fullfile(input_dir, 'cases.json')));
assert(strcmp(metadata.schema, 'v1436-matlab-input-v1'), 'Invalid input schema');
assert(~isfile(output_file), 'Refusing existing output');
items = metadata.items;
if isstruct(items); items = num2cell(items); end
fid = fopen(output_file,'w','n','UTF-8');
assert(fid >= 0,'Cannot write output');
cleanup = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'[');
for i = 1:numel(items)
    it = items{i};
    try
        row = probe_item(input_dir, it);
    catch ex
        row = struct('id',it.id,'kind',it.kind,'status','capture_error', ...
            'error_id',ex.identifier,'error_message',ex.message);
    end
    if i > 1; fprintf(fid,','); end
    fprintf(fid,'%s',jsonencode(row));
end
fprintf(fid,']\n');
end

function row = probe_item(input_dir, it)
assert(~isempty(regexp(it.file,'^[a-z0-9-]+\.bin$','once')), 'Invalid input path');
fid = fopen(fullfile(input_dir,it.file),'r','ieee-le');
assert(fid >= 0,'Cannot open binary input');
cleanup = onCleanup(@() fclose(fid)); %#ok<NASGU>
words = fread(fid,inf,'*uint64');
row = struct('id',it.id,'kind',it.kind,'status','returned');
switch it.kind
    case 'omitnan'
        assert(numel(words) == it.length && it.length >= 1,'Input word count mismatch');
        v = reshape(typecast(words,'double'),it.length,1);
        X = [v, v];
        pmask = ones(it.length,1);
        col = X(pmask>0,1);
        row.echo = packed(col);
        row.sum_omitnan = packed(sum(col,'omitnan'));
        row.nanmean = packed(nanmean(col));
        row.mean_omitnan = packed(mean(col,'omitnan'));
        row.sum_plain = packed(sum(col));
        row.direct_sum_omitnan = packed(sum(v,'omitnan'));
        row.direct_nanmean = packed(nanmean(v));
        row.direct_mean_omitnan = packed(mean(v,'omitnan'));
        row.direct_sum_plain = packed(sum(v));
    case {'corr','corr_robustfit'}
        assert(numel(words) == it.n*(it.width+1) && it.n >= 1 && it.width >= 1,'Input word count mismatch');
        y = reshape(typecast(words(1:it.n),'double'),it.n,1);
        x = reshape(typecast(words(it.n+1:end),'double'),it.width,it.n);
        row.echo_y = packed(y);
        row.echo_x = packed(x);
        row.corr = call_corr(x,y);
        if strcmp(it.kind,'corr_robustfit')
            row.robustfit = call_robustfit(x(1,:),y');
        end
    case 'plain'
        assert(numel(words) == it.length && it.length >= 1,'Input word count mismatch');
        v = reshape(typecast(words,'double'),it.length,1);
        X = [v, v];
        pmask = ones(it.length,1);
        col = X(pmask>0,1);
        row.echo = packed(col);
        row.sum_plain = packed(sum(col));
        row.mean_plain = packed(mean(col));
        row.direct_sum_plain = packed(sum(v));
        row.direct_mean_plain = packed(mean(v));
    otherwise
        error('v1436:kind','Unknown item kind %s',it.kind);
end
end

function out = call_corr(x,y)
lastwarn('','');
r = []; p = [];
try
    console = evalc('[r,p] = corr(x'',y);');
    [message,id] = lastwarn;
    out = struct('status','returned','r',packed(r),'p',packed(p),'console',console, ...
        'warning_id',id,'warning_message',message);
catch ex
    out = struct('status','primitive_error','error_id',ex.identifier,'error_message',ex.message);
end
end

function out = call_robustfit(f,yt)
lastwarn('','');
b = []; stats = struct();
try
    console = evalc('[b,stats] = robustfit(f,yt);');
    [message,id] = lastwarn;
    out = struct('status','returned','beta',packed(b),'console',console, ...
        'warning_id',id,'warning_message',message);
    fields = fieldnames(stats);
    for j = 1:numel(fields)
        field = fields{j};
        value = stats.(field);
        if isa(value,'double') && isreal(value)
            out.stats.(field) = packed(value);
        else
            out.stats.(field) = struct('class',class(value),'shape',size(value));
        end
    end
catch ex
    out = struct('status','primitive_error','error_id',ex.identifier,'error_message',ex.message);
end
end

function value = packed(x)
assert(isa(x,'double') && isreal(x),'Expected real double output');
if isempty(x)
    words = cell(0,1);
else
    words = cellstr(num2hex(x(:)));
end
value = struct('shape',size(x),'words',{words});
end
