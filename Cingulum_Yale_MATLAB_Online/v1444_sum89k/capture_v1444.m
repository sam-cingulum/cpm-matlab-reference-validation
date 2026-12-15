function n=capture_v1444(input,out,rep)
% V1444 sum89k: one repetition of every case, genuine MATLAB built-ins only (sum, mean, nanmean). Each case
% (input/cases.json) is a slice of one master vector (input/p_<dist>.bin), taken by indexing; NaN is planted by
% index assignment at the listed runs; the slice is used as a column, a row (x.'), reshape(x,rows,cols) or
% reshape(x,rows,cols).'; then one call. Output is V1427's layout: words_<rep>.bin (the binary64 words of the
% result, column-major), fields_<rep>.csv (case,field,rows,columns,class,word_bytes; the field is `words` for a
% scored case and `record_only` for an unscored one) and status_<rep>.tsv (case, returned|error, error id/text,
% lastwarn id/text, console, all UTF-8 hex or '-'). No forecast is read.
files=[fopen(fullfile(out,sprintf('words_%d.bin',rep)),'w','ieee-le'), ...
    fopen(fullfile(out,sprintf('fields_%d.csv',rep)),'w'), ...
    fopen(fullfile(out,sprintf('status_%d.tsv',rep)),'w')];
assert(all(files>0));
fprintf(files(2),'case,field,rows,columns,class,word_bytes\n');
fprintf(files(3),'case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex\n');
P=struct();
for d={'fz','an','hm','cx','nz','az'}
    f=fopen(fullfile(input,['p_',d{1},'.bin']),'r','ieee-le'); assert(f>0);
    assert(strcmp(fread(f,8,'uint8=>char')','CPMSUM01')); m=fread(f,1,'uint64');
    v=fread(f,m,'double'); assert(numel(v)==m);
    assert(isempty(fread(f,1,'uint8'))); fclose(f);
    P.(d{1})=v;
end
cs=jsondecode(fileread(fullfile(input,'cases.json')));
assert(isstruct(cs));
n=0;
for j=1:numel(cs)
    q=cs(j); assert(q.id==j);
    x=P.(q.dist)(q.first:q.first+q.count-1);
    assert(numel(q.nan_starts)==numel(q.nan_ends));
    for k=1:numel(q.nan_starts); x(q.nan_starts(k):q.nan_ends(k))=NaN; end
    switch q.orient
        case 'col'; X=x;
        case 'row'; X=x.';
        case 'mat'; X=reshape(x,q.rows,q.cols);
        case 'mat_t'; X=reshape(x,q.rows,q.cols).';
        otherwise; error('v1444:orient','unknown orient %s',q.orient);
    end
    clear x
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() op(q.op,X),1);
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned')
        assert(numel(vals{1})==q.words,'case %d returned %d words, not %d',n,numel(vals{1}),q.words);
        switch q.class
            case 'scored'; put(files,n,'words',vals{1});
            case 'record_only'; put(files,n,'record_only',vals{1});
            otherwise; error('v1444:class','unknown class %s',q.class);
        end
    end
    clear X vals
end
for f=files; fclose(f); end
end

function y=op(name,X)
switch name
    case 'sum'; y=sum(X);
    case 'mean'; y=mean(X);
    case 'sum1'; y=sum(X,1);
    case 'sum2'; y=sum(X,2);
    case 'sum_omitnan'; y=sum(X,'omitnan');
    case 'mean_omitnan'; y=mean(X,'omitnan');
    case 'mean1_omitnan'; y=mean(X,1,'omitnan');
    case 'nanmean'; y=nanmean(X); %#ok<NANMEAN>
    otherwise; error('v1444:op','unknown op %s',name);
end
end

function [state,eid,emsg,wid,wmsg,console,vals]=call(fn,nout)
% One call with its printed text captured by evalc; warnings are reported both by lastwarn and in the console.
state='returned'; eid=''; emsg=''; console=''; vals=cell(1,nout);
lastwarn('','');
try
    console=evalc('[vals{1:nout}]=fn();');
catch ME
    state='error'; eid=ME.identifier; emsg=ME.message;
end
[wmsg,wid]=lastwarn;
end

function record(files,n,state,eid,emsg,wid,wmsg,console)
fprintf(files(3),'%d\t%s\t%s\t%s\t%s\t%s\t%s\n',n,state,hextext(eid),hextext(emsg),hextext(wid),hextext(wmsg),hextext(console));
end

function put(files,n,name,v)
assert(isa(v,'double') && isreal(v) && ~issparse(v), 'case %d field %s is not a real full double', n, name);
fwrite(files(1),typecast(v(:),'uint64'),'uint64');
fprintf(files(2),'%d,%s,%d,%d,double,8\n',n,name,size(v,1),size(v,2));
end

function h=hextext(s)
if isempty(s); h='-'; else; h=sprintf('%02x',unicode2native(char(s),'UTF-8')); end
end
