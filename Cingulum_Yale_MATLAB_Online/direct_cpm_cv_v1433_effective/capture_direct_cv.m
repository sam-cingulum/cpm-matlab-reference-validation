function capture_direct_cv(input_dir, output_dir)
% Draft only; run unchanged upstream cpm_cv.m before independent diagnostics.
% The qualified workflow must pin and verify source bytes and call this twice.
metadata = jsondecode(fileread(fullfile(input_dir, 'cases.json')));
assert(strcmp(metadata.schema, 'v1433-matlab-input-v1'), 'Invalid input schema');
assert(~isfolder(output_dir), 'Refusing existing output directory');
mkdir(output_dir);
for i = 1:numel(metadata.cases)
    c = metadata.cases(i);
    [x,y] = load_words(input_dir,c);
    threshold = hex2num(c.p_threshold);
    rng(c.seed,'twister');
    perm = randperm(c.n);
    rng(c.seed,'twister');
    lastwarn('','');
    prediction = []; outcome = struct();
    console = evalc('[prediction, outcome] = invoke_cv(x,y,threshold,c.k);');
    [warning_message,warning_id] = lastwarn;
    next = rand(1,4);
    result = struct('id',c.id,'source_outcome',outcome,'source_console',console, ...
        'source_warning_id',warning_id,'source_warning_message',warning_message, ...
        'source_prediction',packed(prediction),'permutation_zero_based',perm-1, ...
        'post_source_rng',packed(next));
    % Diagnostics are independent public calls, not internal cpm_cv state.
    if c.k >= 1 && c.k <= c.n && floor(c.n/c.k) > 0
        result.standalone = reconstruct(x,y,threshold,c.k,perm,prediction,outcome);
    else
        result.standalone = struct('status','not_reconstructed_invalid_fold_shape');
    end
    write_json(fullfile(output_dir,[c.id,'.json']),result);
end
end

function [x,y] = load_words(input_dir,c)
assert(~isempty(regexp(c.file,'^[a-z0-9-]+\.bin$','once')), 'Invalid input path');
fid = fopen(fullfile(input_dir,c.file),'r','ieee-le');
assert(fid >= 0,'Cannot open binary input');
cleanup = onCleanup(@() fclose(fid)); %#ok<NASGU>
words = fread(fid,inf,'*uint64');
assert(numel(words) == c.n*(c.width+1),'Input word count mismatch');
y = reshape(typecast(words(1:c.n),'double'),c.n,1);
x = reshape(typecast(words(c.n+1:end),'double'),c.width,c.n);
end

function [prediction,outcome] = invoke_cv(x,y,threshold,k)
prediction = [];
outcome = struct('status','returned','error_id','','error_message','');
try
    prediction = cpm_cv(x,y,threshold,k);
catch ex
    outcome = struct('status','source_error','error_id',ex.identifier,'error_message',ex.message);
end
end

function result = reconstruct(x,y,threshold,k,perm,original,outcome)
n = numel(y);
size_test = floor(n/k);
reconstructed = zeros(n,1);
folds = cell(1,k);
for f = 1:k
    held = perm((f-1)*size_test+1:f*size_test);
    train = setdiff(perm,held);
    lastwarn('','');
    fold_trace = struct(); fold_prediction = []; fold_outcome = struct(); mask = [];
    console = evalc('[fold_trace,fold_prediction,fold_outcome,mask] = invoke_fold(x,y,threshold,train,held);');
    [message,id] = lastwarn;
    folds{f} = struct('fold',f,'train_zero_based',train-1,'held_zero_based',held-1, ...
        'outcome',fold_outcome,'console',console,'warning_id',id,'warning_message',message,'trace',fold_trace);
    lastwarn('','');
    screening = struct();
    screening_console = evalc('screening = diagnose_screening(x,y,threshold,train);');
    [screening_message,screening_id] = lastwarn;
    folds{f}.screening = screening;
    folds{f}.screening_console = screening_console;
    folds{f}.screening_warning_id = screening_id;
    folds{f}.screening_warning_message = screening_message;
    if strcmp(fold_outcome.status,'returned')
        reconstructed(held) = fold_prediction;
        lastwarn('','');
        diagnostic = struct();
        diagnostic_console = evalc('diagnostic = diagnose_fold(x,y,train,held,mask);');
        [diagnostic_message,diagnostic_id] = lastwarn;
        folds{f}.diagnostic = diagnostic;
        folds{f}.diagnostic_console = diagnostic_console;
        folds{f}.diagnostic_warning_id = diagnostic_id;
        folds{f}.diagnostic_warning_message = diagnostic_message;
    end
end
omitted = perm(k*size_test+1:end)-1;
all_returned = all(cellfun(@(fold) strcmp(fold.outcome.status,'returned'),folds));
if all_returned && strcmp(outcome.status,'returned')
    same = isequal(size(original),size(reconstructed)) && ...
        isequal(typecast(original(:),'uint64'),typecast(reconstructed(:),'uint64'));
else
    same = false;
end
result = struct('status','reconstructed','folds',{folds},'omitted_zero_based',omitted, ...
    'all_folds_returned',all_returned,'prediction',packed(reconstructed), ...
    'equals_original_words',same);
end

function [trace,prediction,outcome,mask] = invoke_fold(x,y,threshold,train,held)
trace = struct();
prediction = [];
mask = [];
outcome = struct('status','returned','error_id','','error_message','');
try
    [r,p,mask,beta] = cpm_train(x(:,train),y(train),threshold);
    trace.r = packed(r);
    trace.p = packed(p);
    trace.mask = packed(mask);
    trace.beta = packed(beta);
    prediction = cpm_test(x(:,held),beta,mask);
    trace.prediction = packed(prediction);
catch ex
    outcome = struct('status','source_error','error_id',ex.identifier,'error_message',ex.message);
end
end

function trace = diagnose_screening(x,y,threshold,train)
trace = struct('status','returned');
try
    [r,p] = corr(x(:,train)',y(train));
    mask = (+(r>0))-(+(r<0));
    mask = mask.*(+(p<threshold));
    trace.r = packed(r);
    trace.p = packed(p);
    trace.mask = packed(mask);
    [~,trace.train_summary] = summary_features(x(:,train),mask);
catch ex
    trace.status = 'diagnostic_error';
    trace.error_id = ex.identifier;
    trace.error_message = ex.message;
end
end

function trace = diagnose_fold(x,y,train,held,mask)
trace = struct('status','returned');
try
    [features,trace.train_summary] = summary_features(x(:,train),mask);
    [~,trace.held_summary] = summary_features(x(:,held),mask);
    % Separate public robustfit diagnostic. Preserve actual returned fields.
    try
        [b,stats] = robustfit(features,y(train)');
        trace.standalone_robustfit = struct('status','returned','beta',packed(b));
        fields = fieldnames(stats);
        for j = 1:numel(fields)
            field = fields{j};
            value = stats.(field);
            if isa(value,'double') && isreal(value)
                trace.standalone_robustfit.stats.(field) = packed(value);
            else
                trace.standalone_robustfit.stats.(field) = struct('class',class(value),'shape',size(value));
            end
        end
    catch ex
        trace.standalone_robustfit = struct('status','diagnostic_error','error_id',ex.identifier,'error_message',ex.message);
    end
catch ex
    trace.status = 'diagnostic_error';
    trace.error_id = ex.identifier;
    trace.error_message = ex.message;
end
end

function [features,details] = summary_features(x,mask)
features = zeros(1,size(x,2));
details = cell(1,size(x,2));
for j = 1:size(x,2)
    pos = x(mask>0,j);
    neg = x(mask<0,j);
    pm = nanmean(pos);
    nm = nanmean(neg);
    features(j) = pm-nm;
    details{j} = struct('positive_sum',packed(sum(pos,'omitnan')), ...
        'negative_sum',packed(sum(neg,'omitnan')),'positive_mean',packed(pm), ...
        'negative_mean',packed(nm),'feature',packed(features(j)));
end
end

function value = packed(x)
assert(isa(x,'double') && isreal(x),'Expected real double source output');
if isempty(x)
    words = cell(0,1);
else
    words = cellstr(num2hex(x(:)));
end
value = struct('shape',size(x),'words',{words});
end

function write_json(path,value)
assert(~isfile(path),'Refusing existing result');
fid = fopen(path,'w','n','UTF-8');
assert(fid >= 0,'Cannot write output');
cleanup = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s\n',jsonencode(value));
end
