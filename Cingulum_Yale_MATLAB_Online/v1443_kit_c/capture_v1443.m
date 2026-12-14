function n=capture_v1443(input,out,rep)
% V1443 Kit C: one repetition of every case, genuine MATLAB built-ins only. Cases are numbered 1..N over
% the six families in this fixed order: rf (robustfit), xb (X\B), regress, corr (corr/partialcorr), lasso
% (lasso CV 10), hotelling (Yale T2Hot2ihe). Output is V1427's layout: words_<rep>.bin (the binary64 words of
% every returned field, column-major), fields_<rep>.csv (case,field,rows,columns,class,word_bytes) and
% status_<rep>.tsv (case, returned|error, error id/text, lastwarn id/text, console, all UTF-8 hex or '-').
% Inputs are the stdlib generators' containers (see make_*.py); no forecast is read.
files=[fopen(fullfile(out,sprintf('words_%d.bin',rep)),'w','ieee-le'), ...
    fopen(fullfile(out,sprintf('fields_%d.csv',rep)),'w'), ...
    fopen(fullfile(out,sprintf('status_%d.tsv',rep)),'w')];
assert(all(files>0));
fprintf(files(2),'case,field,rows,columns,class,word_bytes\n');
fprintf(files(3),'case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex\n');
n=0;
stats={'ols_s','robust_s','mad_s','s','resid','rstud','se','covb','coeffcorr','t','p','w','Qy','R','dfe','h','Rtol'};

% rf: [b, stats] = robustfit(X, y)
f=fopen(fullfile(input,'rf.bin'),'r','ieee-le'); assert(f>0);
assert(strcmp(fread(f,8,'uint8=>char')','CPMRFI01')); nc=fread(f,1,'uint64');
for i=1:nc
    d=fread(f,2,'uint64'); r=d(1); k=d(2);
    X=reshape(fread(f,r*k,'double'),r,k); y=fread(f,r,'double');
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() rf(X,y),2);
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned')
        put(files,n,'b',vals{1});
        for q=1:numel(stats); put(files,n,stats{q},vals{2}.(stats{q})); end
    end
end
assert(isempty(fread(f,1,'uint8'))); fclose(f);

% xb: X \ B
f=fopen(fullfile(input,'xb.bin'),'r','ieee-le'); assert(f>0);
assert(strcmp(fread(f,8,'uint8=>char')','CPMMLI01')); nc=fread(f,1,'uint64');
for i=1:nc
    d=fread(f,3,'uint64'); r=d(1); p=d(2); w=d(3);
    X=reshape(fread(f,r*p,'double'),r,p); B=reshape(fread(f,r*w,'double'),r,w);
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() X\B,1);
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned'); put(files,n,'x',vals{1}); end
end
assert(isempty(fread(f,1,'uint8'))); fclose(f);

% regress: b = regress(y, X), double
f=fopen(fullfile(input,'regress.bin'),'r','ieee-le'); assert(f>0);
assert(strcmp(fread(f,8,'uint8=>char')','CPMRGB01')); nc=fread(f,1,'uint64');
for i=1:nc
    d=fread(f,2,'uint64'); r=d(1); p=d(2);
    X=reshape(fread(f,r*p,'double'),r,p); y=fread(f,r,'double');
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() regress(y,X),1);
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned'); put(files,n,'b',vals{1}); end
end
assert(isempty(fread(f,1,'uint8'))); fclose(f);

% corr: [r, p] = corr(X, y, 'type', t) or partialcorr(X, y, Z, 'type', t)
types={'Pearson','Spearman','Kendall','Pearson','Spearman'};
f=fopen(fullfile(input,'corr.bin'),'r','ieee-le'); assert(f>0);
assert(strcmp(fread(f,8,'uint8=>char')','CPMCOR01')); nc=fread(f,1,'uint64');
for i=1:nc
    d=fread(f,4,'uint64'); kind=d(1); r=d(2); c=d(3); zc=d(4);
    X=reshape(fread(f,r*c,'double'),r,c); y=fread(f,r,'double'); Z=reshape(fread(f,r*zc,'double'),r,zc);
    n=n+1; t=types{kind+1};
    if kind>=3
        [state,eid,emsg,wid,wmsg,console,vals]=call(@() partialcorr(X,y,Z,'type',t),2);
    else
        [state,eid,emsg,wid,wmsg,console,vals]=call(@() corr(X,y,'type',t),2);
    end
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned'); put(files,n,'r',vals{1}); put(files,n,'p',vals{2}); end
end
assert(isempty(fread(f,1,'uint8'))); fclose(f);

% lasso: V1386's lasso part, unchanged: the same twister data, call, labels and next draws, in V1386's word order.
lines=strsplit(strtrim(fileread(fullfile(input,'lasso','lasso_cases.csv'))),newline);
assert(strcmp(strtrim(lines{1}),'case,seed,n,p,kind,alpha'));
for li=2:numel(lines)
    v=strsplit(strtrim(lines{li}),','); assert(numel(v)==6);
    seed=str2double(v{2}); r=str2double(v{3}); p=str2double(v{4}); kind=str2double(v{5}); a=str2double(v{6});
    n=n+1;
    [X,y]=lassodata(seed,r,p,kind);
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() lassocase(X,y,a,seed,r),1);
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned'); put(files,n,'lasso',vals{1}); end
end

% hotelling: P = T2Hot2ihe(X, n1, n2, 0.05), Yale's function unchanged
raw=jsondecode(fileread(fullfile(input,'hotelling.json')));
for j=1:numel(raw)
    q=raw(j); a=q.n1; b=q.n2; X=reshape(hex2num(char(q.x)),a+b,q.width);
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() T2Hot2ihe(X,a,b,.05),1);
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned'); put(files,n,'P',vals{1}); end
end
for f=files; fclose(f); end
end

function [b,st]=rf(X,y)
[b,st]=robustfit(X,y);
end

function w=lassocase(X,y,a,seed,r)
rng(seed,'twister');
[Bc,FI]=lasso(X,y,'Alpha',a,'CV',10);
nxt=rand(4,1);
rng(seed,'twister'); cp=cvpartition(r,'KFold',10); lab=zeros(r,1);
for t=1:cp.NumTestSets; lab(cp.test(t))=t; end
L=numel(FI.Lambda);
w=[r;size(X,2);size(Bc,1);size(Bc,2);Bc(:);L;FI.Lambda(:);FI.Intercept(:);FI.MSE(:);FI.SE(:);FI.DF(:); ...
   FI.IndexMinMSE;FI.Index1SE;FI.LambdaMinMSE;FI.Lambda1SE;FI.Alpha;lab;nxt];
end

function [X,y]=lassodata(seed,n,p,kind)
% V1386's generator, unchanged: one statement per operation, so no two operations can be fused.
rng(seed,'twister');
X=rand(n,p)-0.5;e=rand(n,1)-0.5;
switch kind
 case 0
 case 1;X=round(X*4)/4;
 case 2;X(:,mod(seed,p)+1)=0;
 case 3;X(:,p)=X(:,1);
 case 4
  for j=1:p;t=10^(mod(j,5)-2);X(:,j)=t*X(:,j);end
 otherwise;error('bad kind %d',kind);
end
y=X(:,1);t=0.5*X(:,min(2,p));y=y-t;t=0.3*e;y=y+t;
if kind==1;y=round(y*4)/4;end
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
