function n=capture_v1446(input,out,rep)
% V1446 sum89k thread lane (record only): one repetition of V1444's vsum, msum1, msum2 and msum2s cases (222 of
% its 417; vmean is vsum/L and the omitnan cases are left out), in this MATLAB session's thread setting. The cases,
% slices and calls are V1444's (input/cases.json from the same generator), and each case keeps its V1444 id.
% Output is V1427's layout: words_<rep>.bin, fields_<rep>.csv (field `words`) and status_<rep>.tsv. Never scored.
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
    if ~any(strcmp(q.family,{'vsum','msum1','msum2','msum2s'})); continue; end
    % msum2/msum2s are record only in V1444 since lead ruling m1a2771710206276; T records them all the same.
    assert(isempty(q.nan_starts) && (strcmp(q.class,'scored') || any(strcmp(q.family,{'msum2','msum2s'}))));
    x=P.(q.dist)(q.first:q.first+q.count-1);
    switch q.orient
        case 'col'; X=x;
        case 'row'; X=x.';
        case 'mat'; X=reshape(x,q.rows,q.cols);
        case 'mat_t'; X=reshape(x,q.rows,q.cols).';
        otherwise; error('v1446:orient','unknown orient %s',q.orient);
    end
    clear x
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() op(q.op,X),1);
    record(files,q.id,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned')
        assert(numel(vals{1})==q.words,'case %d returned %d words, not %d',q.id,numel(vals{1}),q.words);
        put(files,q.id,'words',vals{1});
    end
    clear X vals
end
for f=files; fclose(f); end
end

function y=op(name,X)
switch name
    case 'sum'; y=sum(X);
    case 'sum1'; y=sum(X,1);
    case 'sum2'; y=sum(X,2);
    otherwise; error('v1446:op','unknown op %s',name);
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
