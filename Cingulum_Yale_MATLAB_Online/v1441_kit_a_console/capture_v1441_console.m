function n=capture_v1441_console(root,out,rep)
% V1441 Kit A amendment 1 (AMENDMENT_ERROR_CONSOLE.md in cingulum-cpm tests/parity/v1441_kit_a): capture_v1441.m with two
% differences and nothing else. (a) call() keeps the text a call printed before it threw: the try is INSIDE evalc, so
% evalc returns its text and the error is read from err_ (capture_v1441.m's call() loses that text, because evalc
% assigns nothing when the call throws). (b) Only the cases named in only.json for the shard run, in cases.json order:
% the 4 cases whose forecast is an error (8, 9, 48, 49) and the 28 controls the amendment names.
% V1441 Kit A: one repetition of every case of one shard (CPM_V1441_SHARD) through unchanged original Yale CPM
% (b903f83: matlab/func cpm_main, matlab/oop cpm/cross) and CPM_OHBM (708999b: kfold_cpm_withmatrix,
% kfold_cpm_partial_withmatrix), called the way the Rust user route says it calls them (each route's
% matlab_call). Synthetic cohorts only; no forecast is read.
%
% Input (lead ruling 1, m1a276300edbaca0): each cohort's edges are written into both triangles by ASSIGNMENT of
% the same word, diagonal +0, never M+M.' (which would turn -0 into +0); before any case of that cohort runs, the
% SHA-256 of the whole nodes x nodes x subjects array must equal the generator's full_array_sha256 (the manifest
% the job pinned), or this function errors and the job refuses.
%
% Output, V1443's layout: words_<rep>.bin (binary64 words of every returned field, column-major),
% fields_<rep>.csv (case,field,rows,columns,class,word_bytes) and status_<rep>.tsv (one row per case, numbered
% 1..N within the shard, then returned|error, the kit-wide case number, the OOP error stage, error id/text,
% last warning id/text, the printed text of the call, and for OOP cases that of evaluate; UTF-8 hex or '-').
% Field names are the Rust route's JSON keys: y_predict, performance (cpm_main); all_r, all_p, pos_mat,
% pos_mat{q}, neg_mat, neg_mat{q}, pred_all (OHBM; pos_mat/neg_mat hold the cell's size, as V1394 did); Y,
% coef_total, coef0_total, lambda_total, q_s, r_pearson, r_rank, mse (OOP).
shard=getenv('CPM_V1441_SHARD');
assert(any(strcmp(shard,{'A1','A2','A3'})),'CPM_V1441_SHARD must be A1, A2 or A3');
spec=jsondecode(fileread(fullfile(root,'cases.json')));
assert(strcmp(spec.schema,'cpm-scale-v1441-cases-v1'));
cases=spec.cases; if isstruct(cases); cases=num2cell(cases); end
cases=cases(cellfun(@(c) strcmp(c.shard,shard),cases));
assert(~isempty(cases));
% Amendment 1: keep only the cases named for this shard in only.json (pinned by the workflow), and require each of them.
only=jsondecode(fileread(fullfile(root,'only.json')));
assert(isstruct(only) && isequal(sort(fieldnames(only)),{'A2';'A3'}) && isfield(only,shard));
want=only.(shard)(:).';
assert(all(want==round(want)) && issorted(want,'strictascend'));
keep=cellfun(@(c) any(c.case==want),cases);
cases=cases(keep);
assert(isequal(reshape(cellfun(@(c) c.case,cases),1,[]),want),'only.json names a case that cases.json does not hold for shard %s',shard);
% The class branch always builds cpm(g,opts) and the cross branch passes c.model, so each OOP case must name the
% model its branch runs (class and cross: cpm; cross_rcpm: rcpm). Checked for the whole shard before any case runs.
oop={'class','cpm';'cross','cpm';'cross_rcpm','rcpm'};
for i=1:numel(cases)
    k=find(strcmp(cases{i}.route,oop(:,1)));
    if ~isempty(k)
        assert(isfield(cases{i},'model') && strcmp(cases{i}.model,oop{k,2}), 'V1441:caseModel', ...
            'kit case %d (%s) must name model %s',cases{i}.case,cases{i}.route,oop{k,2});
    end
end
input=fullfile(root,'input');
yale=fullfile(root,'upstream','yale','matlab');
ohbm=fullfile(root,'upstream','ohbm');
files=[fopen(fullfile(out,sprintf('words_%d.bin',rep)),'w','ieee-le'), ...
    fopen(fullfile(out,sprintf('fields_%d.csv',rep)),'w'), ...
    fopen(fullfile(out,sprintf('status_%d.tsv',rep)),'w')];
assert(all(files>0));
fprintf(files(2),'case,field,rows,columns,class,word_bytes\n');
fprintf(files(3),['case\tstatus\tkit_case\terror_stage\terror_id_hex\terror_text_hex\twarning_id_hex\t' ...
    'warning_text_hex\tconsole_hex\tevaluate_console_hex\n']);
loaded={'',''}; X={[],[]}; B={[],[]}; M={[],[]};
n=0;
for i=1:numel(cases)
    c=cases{i};
    t0=tic;
    % The training cohort in slot 1, the test cohort (cross) in slot 2; each loaded and checked once per run.
    names={c.cohort}; if isfield(c,'test'); names{2}=c.test; end
    for s=1:numel(names)
        if ~strcmp(loaded{s},names{s})
            X{s}=[]; B{s}=[]; %#ok<NASGU>
            [X{s},B{s},M{s}]=load_cohort(input,names{s});
            loaded{s}=names{s};
        end
    end
    y=column(B{1},M{1},c.y);
    stage='-'; eid=''; emsg=''; console=''; econsole=''; fieldnames_={}; vals={};
    lastwarn('','');
    switch c.route
        case 'yale_main'
            d=use(fullfile(yale,'func'),{'cpm_main','cpm_check_errors','cpm_cv','cpm_train','cpm_test'});
            rng(c.seed,'twister');
            [ok,eid,emsg,console,v]=call(@() cpm_main(X{1},y,'pthresh',c.p,'kfolds',c.kfolds),2);
            if ok; fieldnames_={'y_predict','performance'}; vals=v; end
        case {'ohbm','partial'}
            if strcmp(c.route,'ohbm')
                d=use(ohbm,{'kfold_cpm_withmatrix'});
                rng(c.seed,'twister');
                if isfield(c,'type')
                    [ok,eid,emsg,console,v]=call(@() kfold_cpm_withmatrix(X{1},y,c.kfolds,c.iterations,c.p,c.type),5);
                else
                    [ok,eid,emsg,console,v]=call(@() kfold_cpm_withmatrix(X{1},y,c.kfolds,c.iterations,c.p),5);
                end
            else
                d=use(ohbm,{'kfold_cpm_partial_withmatrix'});
                Z=column(B{1},M{1},c.covariates);
                rng(c.seed,'twister');
                [ok,eid,emsg,console,v]=call(@() kfold_cpm_partial_withmatrix(X{1},y,Z,c.kfolds,c.iterations,c.p,c.type),5);
            end
            if ok
                [ar,ap,pm,nm,pa]=deal(v{:});
                fieldnames_={'all_r','all_p','pred_all','pos_mat'}; vals={ar,ap,pa,size(pm)};
                for q=1:numel(pm); fieldnames_{end+1}=sprintf('pos_mat{%d}',q); vals{end+1}=pm{q}; end %#ok<AGROW>
                fieldnames_{end+1}='neg_mat'; vals{end+1}=size(nm); %#ok<AGROW>
                for q=1:numel(nm); fieldnames_{end+1}=sprintf('neg_mat{%d}',q); vals{end+1}=nm{q}; end %#ok<AGROW>
            end
        case {'class','cross','cross_rcpm'}
            d=use(fullfile(yale,'oop'),{'cpm','rcpm','cross','predictory','group','subject','phenotype'});
            ok=false;
            try
                stage='group';
                if strcmp(c.route,'class')
                    g=buildgroup(X{1});
                    control=[]; if isfield(c,'control'); control=column(B{1},M{1},c.control); end
                    p=phenotype("synthetic",y);
                    opts=struct('control',control,'phenotype',p,'k',c.kfolds,'thresh',c.p,'seed',c.seed);
                    stage='construct'; obj=cpm(g,opts); %#ok<NASGU>
                else
                    g1=buildgroup(X{1}); g2=buildgroup(X{2});
                    p1=phenotype("synthetic",y); p2=phenotype("synthetic",column(B{2},M{2},c.y));
                    opts=struct('control',[],'phenotype',p1,'phenotype1',p1,'phenotype2',p2,'model',string(c.model), ...
                        'k',c.kfolds,'thresh',c.p,'seed',c.seed);
                    stage='construct'; obj=cross(g1,g2,opts); %#ok<NASGU>
                end
                clear g g1 g2
                stage='run'; rng(c.seed,'twister');
                console=evalc('obj.run();');
                stage='evaluate';
                econsole=evalc('obj.evaluate();');
                ok=true; stage='-';
                fieldnames_={'Y','coef_total','coef0_total','lambda_total','q_s','r_pearson','r_rank','mse'};
                vals={obj.Y,obj.coef_total,obj.coef0_total,obj.lambda_total,obj.q_s,obj.r_pearson,obj.r_rank,obj.mse};
            catch e
                eid=e.identifier; emsg=e.message;
            end
            clear obj g g1 g2 p p1 p2 opts
        otherwise
            error('bad route %s',c.route);
    end
    [wmsg,wid]=lastwarn;
    rmpath(d);
    n=n+1;
    state='returned'; if ~ok; state='error'; end
    fprintf(files(3),'%d\t%s\t%d\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n',n,state,c.case,stage,hextext(eid),hextext(emsg), ...
        hextext(wid),hextext(wmsg),hextext(console),hextext(econsole));
    for q=1:numel(vals); put(files,n,fieldnames_{q},vals{q}); end
    fprintf('V1441 %s rep %d case %d (kit case %d, %s, %s): %s %s in %.1f s\n',shard,rep,n,c.case,c.route, ...
        c.cohort,state,eid,toc(t0));
end
assert(fclose(files(1))==0 && fclose(files(2))==0 && fclose(files(3))==0);
end

function [ok,eid,emsg,console,vals]=call(fn,nout)
% One call with its printed text captured by evalc (warnings are in it and in lastwarn). The try is inside evalc, so
% the text printed before an error is returned with the same evalc formatting; the error is read from err_.
ok=true; eid=''; emsg=''; console=''; vals=cell(1,nout); err_=[];
console=evalc('try, [vals{1:nout}]=fn(); catch ME_, err_=ME_; end');
if ~isempty(err_)
    ok=false; eid=err_.identifier; emsg=err_.message;
end
end

function [A,B,m]=load_cohort(input,name)
% The generator's files: edges subject-major in row-major upper-triangle order ((1,2), (1,3), ..., (2,3), ...),
% written into both triangles by assignment (same word, sign of zero kept), diagonal +0; behaviour column-major.
m=jsondecode(fileread(fullfile(input,[name '.json'])));
assert(strcmp(m.schema,'cpm-scale-v1441-inputs-v1') && strcmp(m.cohort,name));
R=m.regions; n=m.subjects; ne=m.edges; nb=numel(m.behaviour);
assert(ne==R*(R-1)/2);
up=zeros(ne,1); lo=zeros(ne,1); e=0;
for a=1:R-1
    for b=a+1:R
        e=e+1; up(e)=a+(b-1)*R; lo(e)=b+(a-1)*R;
    end
end
fid=fopen(fullfile(input,m.files.edges.name),'r','ieee-le'); assert(fid>=0);
A=zeros(R,R,n);
md=java.security.MessageDigest.getInstance('SHA-256');
for s=1:n
    v=fread(fid,ne,'*double'); assert(numel(v)==ne);
    S=zeros(R); S(up)=v; S(lo)=v; A(:,:,s)=S;
    md.update(typecast(typecast(S(:),'uint8'),'int8'));
end
assert(isempty(fread(fid,1,'uint8'))); fclose(fid);
h=sprintf('%02x',typecast(md.digest(),'uint8'));
assert(strcmp(h,m.full_array_sha256), ...
    'V1441 refused cohort %s: the rebuilt array''s SHA-256 %s is not the generator''s %s',name,h,m.full_array_sha256);
fid=fopen(fullfile(input,m.files.behav.name),'r','ieee-le'); assert(fid>=0);
B=fread(fid,[n nb],'*double'); fclose(fid);
assert(isequal(size(B),[n nb]));
fprintf('V1441 cohort %s: %d x %d x %d, full array SHA-256 %s (equal to the generator''s)\n',name,R,R,n,h);
end

function y=column(B,m,names)
if ischar(names); names={names}; end
idx=cellfun(@(s) find(strcmp(m.behaviour,s)),names);
assert(numel(idx)==numel(names));
y=B(:,idx);
end

function g=buildgroup(A)
% V1388's helper (run_v1388.m): one subject object per subject of the cohort, then a group.
n=size(A,3);
subs(1,n)=subject;
for i=1:n
    subs(i)=subject(A(:,:,i,:),i,"synthetic","none");
end
g=group(subs);
end

function d=use(folder,fns)
% T0's helper (time_cases.m): the pinned upstream folder on the path, each named function resolving to it.
addpath(folder);
for j=1:numel(fns)
    assert(strcmp(which(fns{j}),fullfile(folder,[fns{j} '.m'])),'%s is not the pinned upstream file',fns{j});
end
d=folder;
end

function put(files,n,name,v)
assert(isnumeric(v)||islogical(v),'case %d field %s is not numeric',n,name);
assert(isreal(v) && ~issparse(v) && ismatrix(v),'case %d field %s is not a real full matrix',n,name);
fwrite(files(1),typecast(double(v(:)),'uint64'),'uint64');
fprintf(files(2),'%d,%s,%d,%d,%s,8\n',n,name,size(v,1),size(v,2),class(v));
end

function h=hextext(s)
if isempty(s); h='-'; else; h=sprintf('%02x',unicode2native(char(s),'UTF-8')); end
end
