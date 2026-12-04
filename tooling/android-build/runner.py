#!/usr/bin/env python3
"""Trusted runner entry points. Gradle source is built in a separate, keyless job."""
import base64, hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile, urllib.parse, urllib.request, urllib.error, uuid, zipfile
ORIGIN='https://petalix-control.caroliinaconsultant.chatgpt.site'
REPOSITORY=os.environ.get('GITHUB_REPOSITORY','')
CERTIFICATE='b6809a3733b57474d01a7b77bcddef1241b7f85f35f04142d52ed68071cd1ba1'
NATIVE_PANEL_RECIPES = {
    'petalix-native-panel-13-1-v1': (
        '1.1.0-beta.13.1', 'c0c9e8a2bf8bf0de8645438f9365d37c97da9f6e'
    ),
    'petalix-native-panel-13-2-v1': (
        '1.1.0-beta.13.2', '6e18ff250d93c0c1bac64bda75f49b035027ab99'
    ),
}
PETALIX_UNIVERSAL_LIMIT_BYTES = 159_000_000
GLASS_PANEL_BASE_RECIPE = 'petalix-native-panel-13-2-v1'


def glass_candidate():
    return os.environ.get('PETALIX_GLASS_CANDIDATE') == 'true'


def glass_baseline_4172():
    return os.environ.get('PETALIX_GLASS_BASELINE_4172') == 'true'


def verify_glass_job(item, *, baseline_4172=None):
    if not item or item.get('recipeRevision') != GLASS_PANEL_BASE_RECIPE or (
        item.get('source', {}).get('sha') != NATIVE_PANEL_RECIPES[GLASS_PANEL_BASE_RECIPE][1]
    ):
        raise RuntimeError('The panel must authorize a Petalix 13.2 build for the guide candidate.')
    baseline_4172 = glass_baseline_4172() if baseline_4172 is None else baseline_4172
    minimum_version = 1795284172 if baseline_4172 else 1794797682
    if item['versionCode'] <= minimum_version:
        raise RuntimeError('The guide candidate needs a higher version than the previous published Petalix candidate.')

MOTION_CUE_HASHES={
 'apple':'7ec46ef15537e2cf99504e6be1da26a9042a8eb08399c7f0d60ee44d91e5294f',
 'disney':'88a28a203d198b97ec46055d41ee8b4421f3aa3a869b414604f7975c40b28cf5',
 'hulu':'9884d2affac093df38beaa3e9057ffcb2e6f9ca6370359389e58efd6ef1b3867',
 'max':'ce346527a559a40bc4aa7a2f16edff9a5f3816f4235db5453f73ac92c0fd97be',
 'netflix':'c4536bf9a579e61980d075d9922dcd3f19fbc126f86ca0f911813bf1caad6a10',
 'paramount':'e76651a621686098a986517098f362589a4dddb363fc88dd8ef67d859e395d8f',
 'peacock':'90cad95244fd2a602c3805cda6a36d594c035641959b8fa384c42f721a7661ba',
 'pluto':'95dd9ad10047b04e4f407e519870909ee614c5ee84251896e4386cdfb70e80a6',
 'prime':'a79723a41aa9c9d4e2171e653bae234924ceedaebf8772873d7f0ff64d5a7bc9',
 'startup':'b505382dbe7d6f55cb326584f707ece451331aa9698c0c08dcb5a4e59d12c74d',
 'tubi':'2010103a57fbb6daccabb890f13b83d07dc6627a9c7522e27ac155484389febf',
}
def verify_motion_audio(archive):
    # Android's resource optimizer shortens paths (e.g. res/4b.wav).
    # Verify every original cue's actual bytes instead of assuming its ZIP path.
    hashes={hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist() if name.endswith('.wav')}
    for cue,digest in MOTION_CUE_HASHES.items():
        if digest not in hashes:raise RuntimeError('Packaged Petalix sound cue missing or changed: '+cue)
def verify_certificate(output):
    # New apksigner versions prefix signer lines with the Android SDK range.
    digests=set(re.findall(r'certificate SHA-256 digest:\s*([a-f0-9]{64})\b',output,re.I))
    if digests!={CERTIFICATE}:
        raise RuntimeError('App signing certificate mismatch: '+(', '.join(sorted(digests)) or 'no SHA-256 certificate reported'))
def http_json(url,body=None,headers=None):
    req=urllib.request.Request(url,data=None if body is None else json.dumps(body).encode(),headers={'User-Agent':'Mozilla/5.0 STCC-Petalix-Builder/1.0',**({'Content-Type':'application/json'} if body is not None else {}),**(headers or {})})
    try:
        with urllib.request.urlopen(req,timeout=90) as response:return json.load(response)
    except urllib.error.HTTPError as error:
        if url.startswith(ORIGIN+'/api/build/'):
            try:
                reason=json.loads(error.read()).get('reason','unknown')
                if re.fullmatch(r'[A-Za-z]{1,40}',str(reason)):print('Build authentication check: '+str(reason),flush=True)
            except (ValueError,TypeError):pass
        raise
def panel(action,body):
    endpoint=os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']+'&audience='+urllib.parse.quote(ORIGIN,safe='')
    token=http_json(endpoint,headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})['value']
    return http_json(ORIGIN+'/api/build/'+action,body,{'X-Build-Identity':token})
def job():return json.loads(os.environ['PANEL_JOB'])
def run(args,**kw):return subprocess.run([str(v) for v in args],check=True,**kw)
def claim():
    glass = glass_candidate()
    owner_test = os.environ.get('PETALIX_4172_VOD_LOCALS_TEST') == 'true'
    event = os.environ.get('GITHUB_EVENT_NAME')
    owner_merge = owner_test and event == 'push' and os.environ.get('PETALIX_4172_OWNER_REQUEST') == 'true'
    rebuild = os.environ.get('REBUILD_BUILD_ID', '').strip()
    if owner_test and (
        os.environ.get('GITHUB_REF') != 'refs/heads/main'
        or (event != 'workflow_dispatch' and not owner_merge)
        or rebuild != '2e6d3057-ba82-4240-a4b9-fbae25eda333'
        or glass or os.environ.get('PETALIX_UI2_TEST') == 'true'
    ):
        raise RuntimeError('Request the VOD and locals owner test from main using the signed 4172 baseline.')
    requested_job = None
    repair=pathlib.Path('tooling/android-build/repair-request.json')
    if repair.exists() and not glass and not owner_test:
        request=json.loads(repair.read_text())
        panel('repair',request)
    if glass and (not rebuild or os.environ.get('PETALIX_UI2_TEST') == 'true'):
        raise RuntimeError('Choose a finished Petalix 13.2 build and the guide candidate option only.')
    if os.environ.get('PETALIX_UI2_TEST')=='true' and not rebuild:
        raise RuntimeError('Petalix 2 UI can only use an explicitly authorized manual panel rebuild ID')
    if rebuild:
        if (event != 'workflow_dispatch' and not owner_merge) or not re.fullmatch(r'[a-f0-9-]{36}',rebuild):raise RuntimeError('Choose a valid finished panel build for a manual rebuild.')
        if glass or owner_test:
            request = str(uuid.uuid5(uuid.NAMESPACE_URL, REPOSITORY + '/actions/runs/' + os.environ['GITHUB_RUN_ID']))
            result = panel('repair', {'requestId': request, 'buildId': rebuild, 'recipeRevision': GLASS_PANEL_BASE_RECIPE})
            if owner_test:
                requested_job = (result.get('build') or {}).get('id') or result.get('id') or request
        else:
            panel('rebuild',{'id':rebuild,**({'ui2Test':True} if os.environ.get('PETALIX_UI2_TEST')=='true' else {})})
    value=panel('claim',{})['job']
    scoped_sha = value.get('guide4172WorkflowSha') if value else None
    if scoped_sha and scoped_sha != os.environ.get('GITHUB_WORKFLOW_SHA'):
        raise RuntimeError('This workflow did not own the requested 4172 build.')
    if owner_test and (not value or value['id'] != requested_job):
        raise RuntimeError('The panel did not return the requested owner test job.')
    baseline_4172 = bool(scoped_sha or owner_test)
    if owner_test and value['versionCode'] <= 1795927903:
        raise RuntimeError('The owner test needs a higher version than the signed 4172 baseline.')
    if glass or baseline_4172:
        verify_glass_job(value, baseline_4172=baseline_4172)
    if os.environ.get('PETALIX_UI2_TEST')=='true' and not value:
        raise RuntimeError('The Petalix Control server did not authorize a rebuild job; no APK was signed.')
    if os.environ.get('PETALIX_UI2_TEST')=='true' and value.get('recipeRevision')!='petalix2-fullscreen-test-v1':
        raise RuntimeError('The panel returned a different build recipe; no Petalix 2 APK was signed.')
    with open(os.environ['GITHUB_OUTPUT'],'a') as output:
        output.write('has_job='+('true' if value else 'false')+'\n')
        output.write('guide_baseline_4172='+('true' if baseline_4172 else 'false')+'\n')
        output.write('job='+json.dumps(value,separators=(',',':'))+'\n')
    print('Build runner authorized. '+('A queued build was claimed.' if value else 'No queued build.'))
def fail():
    item=job()
    if item:panel('failed',{'id':item['id'],'error':'Build or verification failed. Open the build log for the failing check; no customer update was deployed.'})
def defaults():
    item=job();value=panel('defaults',{'id':item['id']})
    manifest=value.get('manifest','')
    if not manifest:raise RuntimeError('The shared app addon configuration is unavailable.')
    print('::add-mask::'+manifest)
    tmdb=value.get('tmdbApiKey','')
    if not re.fullmatch('[a-fA-F0-9]{32}',tmdb):raise RuntimeError('Configure the TMDB API key in the panel before building.')
    print('::add-mask::'+tmdb)
    with open(os.environ['GITHUB_ENV'],'a') as output:
        output.write('PETALIX_VOD_MANIFEST='+manifest+'\n')
        output.write('TMDB_API_KEY='+tmdb+'\n')
def android_tools():
    root=pathlib.Path(os.environ.get('ANDROID_HOME') or os.environ['ANDROID_SDK_ROOT'])/'build-tools'
    choices=sorted(root.glob('*/apksigner'),key=lambda p:[int(x) if x.isdigit() else 0 for x in p.parent.name.split('.')])
    if not choices:raise RuntimeError('Android build tools are unavailable.')
    return choices[-1].parent

def sign_and_release():
    item=job();out=pathlib.Path('release');out.mkdir(exist_ok=True)
    recipe = item.get('recipeRevision')
    native = recipe in NATIVE_PANEL_RECIPES
    latest_native = recipe == 'petalix-native-panel-13-2-v1'
    glass = glass_candidate()
    if glass:
        verify_glass_job(item)
    if native and item.get('source', {}).get('sha') != NATIVE_PANEL_RECIPES[recipe][1]:
        raise RuntimeError('Native customer build identity changed')
    ui2=os.environ.get('PETALIX_UI2_TEST')=='true'
    petalix_only=os.environ.get('PETALIX_ONLY_TEST')=='true'
    if petalix_only and not ui2 and not native:
        raise RuntimeError('Petalix-only publication requires the authorized UI2 test mode')
    if ui2:
        from home_baseline import UPSTREAM
        if os.environ.get('GITHUB_EVENT_NAME')!='workflow_dispatch':
            raise RuntimeError('Authorized Petalix 2 build requires explicit manual workflow dispatch')
        if item.get('source',{}).get('sha')!=UPSTREAM:
            raise RuntimeError('Authorized Petalix 2 requires its pinned original Home baseline')
    from home_baseline import RECIPE,FILES,RELEASE_ID,baseline_url,verify_preserved_source
    trial=item.get('recipeRevision') in ['seek-service-templates-test-v1','seek-service-templates-branding-test-v2']
    branding=item.get('recipeRevision')=='seek-service-templates-branding-test-v2'
    home=item.get('recipeRevision')==RECIPE or trial
    defaults=panel('defaults',{'id':item['id']});tmdb=defaults.get('tmdbApiKey','');legacy=defaults.get('manifest','')
    if not re.fullmatch('[a-fA-F0-9]{32}',tmdb):raise RuntimeError('TMDB verification configuration is missing.')
    print('::add-mask::'+tmdb)
    # This runs on a fresh signing runner, which has not executed upstream source.
    credentials=panel('credentials',{'id':item['id']});cfg=credentials['config']
    for field in ['store_password','key_password','alias']:print('::add-mask::'+str(cfg[field]))
    env=dict(os.environ,SIGN_STORE_PASSWORD=cfg['store_password'],SIGN_KEY_PASSWORD=cfg['key_password'])
    tools=android_tools();artifacts=pathlib.Path('artifacts')
    with tempfile.TemporaryDirectory(prefix='android-signing-') as private:
        key=pathlib.Path(private)/'release.jks';key.write_bytes(base64.b64decode(credentials['key']));key.chmod(0o600)
        brands=[('petalix','Petalix','com.petalix.iptv.preview',0)] if petalix_only or native else [('petalix','Petalix','com.petalix.iptv.preview',0),('stcc','STCC','com.stcc.iptv',1)]
        for brand,label,package,offset in brands:
            number=item['versionCode']+offset;version='1.1.0-'+brand+'.panel'+str(number)
            is_ui2=ui2 and brand=='petalix'
            apk_name=(label+'-UI2-Authorized-Test-'+str(number)+'.apk') if is_ui2 else ((label+'-Seek-Previews-and-Service-Templates-Test.apk') if trial else label+'-'+str(number)+'.apk')
            apk=out/apk_name;aligned=pathlib.Path(private)/(brand+'-aligned.apk')
            candidates=list(artifacts.rglob(brand+'-unsigned.apk'))
            if len(candidates)!=1:raise RuntimeError('Expected exactly one APK for '+brand)
            run([tools/'zipalign','-f','-P','16','4',candidates[0],aligned])
            run([tools/'apksigner','sign','--ks',key,'--ks-key-alias',cfg['alias'],'--ks-pass','env:SIGN_STORE_PASSWORD','--key-pass','env:SIGN_KEY_PASSWORD','--out',apk,aligned],env=env)
            verified=run([tools/'apksigner','verify','--verbose','--print-certs',apk],capture_output=True,text=True).stdout.lower()
            verify_certificate(verified)
            badging=run([tools/'aapt','dump','badging',apk],capture_output=True,text=True).stdout
            if latest_native:
                with zipfile.ZipFile(apk) as archive:
                    architectures = {
                        name.split('/')[1] for name in archive.namelist()
                        if name.startswith('lib/') and name.endswith('.so')
                    }
                if architectures != {'arm64-v8a', 'armeabi-v7a'}:
                    raise RuntimeError(f'Android TV APK has unexpected architectures: {sorted(architectures)}')
                if apk.stat().st_size >= PETALIX_UNIVERSAL_LIMIT_BYTES:
                    raise RuntimeError(f'Signed APK exceeds the 159 MB limit ({apk.stat().st_size:,} bytes)')
            if not all(v in badging for v in ["name='"+package+"'","versionCode='"+str(number)+"'","versionName='"+version+"'"]):raise RuntimeError('App identity or version mismatch')
            if 'management-v3' not in run(['unzip','-p',apk,'classes.dex'],capture_output=True).stdout.decode('latin1'):
                # R8 can place the managed client in another dex file; inspect all dex strings.
                with zipfile.ZipFile(apk) as z:
                    if not any(b'management-v3' in z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)):raise RuntimeError('Managed client capability missing')
            with zipfile.ZipFile(apk) as z:
                if not any(b'device-updates-v1' in z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)):raise RuntimeError('Individual-device update capability missing')
                for capability in ([b'panel-session-origin-v1',b'service-hubs-v1'] if is_ui2 or native else [b'panel-session-origin-v1',b'seek-previews-test-v1',b'service-hubs-v1'] if trial else [b'panel-session-origin-v1'] if home else [b'pengu-play-panel-v1',b'service-hubs-v1',b'panel-session-origin-v1']):
                    if not any(capability in z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)):raise RuntimeError('Test app capability missing: '+capability.decode())
                if legacy and any(legacy.encode() in z.read(n) or legacy.removesuffix('/manifest.json').encode() in z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n) or n.startswith('assets/')):raise RuntimeError('A private built-in Pengu Play URL remains in the APK')
                if not native and not home and not is_ui2 and not any(b'pengu-play-v1' in z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)):raise RuntimeError('Pengu Play access capability missing')
                if not native and not home and not is_ui2 and not any(b'home-services-first-v1' in z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)):raise RuntimeError('Streaming Services first-row capability missing')
                if is_ui2:
                    dex_files=[n for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)]
                    for marker in [b'petalix-motion-v2',b'petalix-visible-intro-v2',b'petalix-distinct-service-layouts-v3',b'petalix-native-guide-v14',b'management-v4',b'remote-control-v1']:
                        if not any(marker in z.read(n) for n in dex_files):
                            raise RuntimeError('Visible Petalix motion capability missing: '+marker.decode())
                    verify_motion_audio(z)
                    media_manifest=json.loads((pathlib.Path(__file__).parent/'service-media-manifest.json').read_text())
                    for sid,entry in media_manifest['media'].items():
                        clip='assets/petalix2/service-media/'+sid+'.mp4'
                        if hashlib.sha256(z.read(clip)).hexdigest()!=entry['sha256']:raise RuntimeError('Bundled service intro mismatch: '+sid)
                    for asset in ['assets/licenses/ARVIO-LICENSE.txt','assets/licenses/ARVIO-NOTICE.txt','assets/petalix2/service-logos/apple.svg']:
                        if asset not in z.namelist():raise RuntimeError('ARVIO/locals asset missing: '+asset)
                    from petalix_ui2_patch import AUTHORIZED_PACKAGE
                    if package != AUTHORIZED_PACKAGE:
                        raise RuntimeError('Petalix 2 was not built with the original approved package')
                    from json import loads
                    catalog='assets/petalix2/service-catalogs.json'
                    if catalog not in z.namelist():
                        raise RuntimeError('Petalix 2 service catalog missing')
                    doc=loads(z.read(catalog))
                    if len(doc)!=1 or len(doc[0].get('folders',[]))!=10:
                        raise RuntimeError('Petalix 2 should have 10 service-specific browsing folders')
                if not native and not any(tmdb.encode() in z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)):raise RuntimeError('The TMDB key was not included in the built app.')
            source_candidates=list(artifacts.rglob(brand+'-source.zip'))
            if len(source_candidates)!=1:raise RuntimeError('Corresponding source missing')
            source_name=(label+'-UI2-Authorized-Test-'+str(number)+'-Source.zip') if is_ui2 else ((label+'-Seek-Previews-and-Service-Templates-Test-Source.zip') if trial else label+'-'+str(number)+'-Source.zip')
            source=out/source_name;shutil.copyfile(source_candidates[0],source)
            meta={'testOnly':True,'supportsPanelSessionOrigin':True,'supportsServiceHubs':not home,'supportsPanelPenguPlay':not home,'supportsPenguPlay':not home,'supportsServicesFirst':not home,'supportsDeviceUpdates':True,'supportsTmdbEnrichment':True,'packageName':package,'certificateSha256':CERTIFICATE,'versionCode':number,'versionName':version,'sha256':hashlib.sha256(apk.read_bytes()).hexdigest(),'sizeBytes':apk.stat().st_size,'minSdk':24,'assetName':apk.name,'sourceAssetName':source.name,'upstreamTag':item['source']['tag'] or 'commit-'+item['source']['sha'][:10],'upstreamCommit':item['source']['sha'],'notes':'Test build: service-first Home, branded service hubs, full TMDB rows and metadata, trailer previews after service selection, duplicate reduction, panel-only Pengu Play, and saved activation across the verified panel-address migration. Customer rollout requires manual testing approval. Physical TV verification is still required.'}
            if trial and not is_ui2:
                with zipfile.ZipFile(apk) as z:
                    for abi in ['armeabi-v7a','arm64-v8a']:
                        if 'lib/'+abi+'/libnuviothumb.so' not in z.namelist():raise RuntimeError('Native thumbnail decoder missing for '+abi)
                    test_collection=json.loads(z.read('assets/service-templates-test.json'))
                    if test_collection[0]['id']!='collection-service-templates-test-v1' or len(test_collection[0]['folders'])!=10:raise RuntimeError('Service-template test asset missing')
            if home and not is_ui2:
                original=pathlib.Path(private)/FILES[brand][0]
                req=urllib.request.Request(baseline_url(brand),headers={'User-Agent':'STCC-Petalix-Signing-Verification'})
                with urllib.request.urlopen(req,timeout=180) as response,original.open('wb') as target:shutil.copyfileobj(response,target)
                if trial:
                    from seek_previews_patch import verify_trial_source
                    verified_source=verify_trial_source(original,source,brand,branding=branding)
                else:verified_source=verify_preserved_source(original,source,brand)
                meta.update(homeLayoutBaselineReleaseId=RELEASE_ID,homeLayoutSourceSha256=verified_source,notes='Original Home layout retained: Live TV, Continue Watching and Streaming Services. Includes the daily PIN persistence fix and the current saved-login repair for the new panel address. All source changes are limited to activation, connection policy, version configuration and their tests. No built-in private Pengu Play URL. Requires testing on your TVs before customer use.')
            if trial and not is_ui2:
                meta.pop('homeLayoutBaselineReleaseId',None);meta.pop('homeLayoutSourceSha256',None)
                meta.update(supportsSeekPreviews=True,supportsServiceTemplates=True,supportsServiceHubs=True,trialOriginalHomeReleaseId=RELEASE_ID,trialOriginalHomeSourceSha256=verified_source,recipeRevision=item['recipeRevision'],supportsLargerBranding=branding,notes='TEST ONLY: original Live TV / Continue Watching / Streaming Services Home retained, with current PIN repair. Opt-in native seek thumbnails generate locally without a thumbnail API key; 32-bit and 64-bit ARM decoders included. Settings > Playback has test controls for HD-only / HD+4K previews and a separate Service Templates Test collection with distinct provider, studio, network and genre queries. Preview-owned caches are bounded and cleared after playback. No new live panel feature controls. Physical testing on Fire TV, onn and Shield is required before customer use.')
            if branding and not is_ui2:
                with zipfile.ZipFile(apk) as z:
                    if not any(b'large-branding-test-v2' in z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)):raise RuntimeError('Larger test branding capability missing')
                meta['notes']+=' In-app logos are larger, with the new metallic Petalix wordmark and original STCC artwork retained.'
            if is_ui2:
                from petalix_ui2_patch import verify_authorized_source_archive, PINNED_UI2_SOURCE
                original=pathlib.Path(private)/FILES['petalix'][0]
                req=urllib.request.Request(baseline_url('petalix'),headers={'User-Agent':'STCC-Petalix-Signing-Verification'})
                with urllib.request.urlopen(req,timeout=180) as response,original.open('wb') as target:shutil.copyfileobj(response,target)
                verify_authorized_source_archive(original,source)
                meta.update(
                    supportsPetalix2FullscreenUi=True,
                    supportsAllSettings=True,
                    supportsRemoteControl=True,
                    supportsServiceHubs=True,
                    supportsDeviceUpdates=True,
                    usesExistingPetalixActivation=True,
                    usesExistingPetalixSigning=True,
                    originalPetalixUiSourceCommit=PINNED_UI2_SOURCE,
                    customerRolloutApproved=False,
                    physicalDeviceActivationVerified=False,
                    notes='Petalix 2 FULL UI TEST, properly signed with original Petalix release certificate, using original com.petalix.iptv.preview application ID and original PIN integration. Installs as an UPDATE over existing Petalix (not side-by-side). Not customer-approved until a real Shield/Android TV activation and playback smoke test passes. No automatic customer deployment.'
                )
            if native:
                with zipfile.ZipFile(apk) as z:
                    dex=b''.join(z.read(n) for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n))
                    for marker in [b'PetalixPanelSettings',b'PetalixLocalsActivity',b'native-panel-settings-v1',b'favorites-backup-v1',b'petalix-stock-native-v1',b'management-v4',b'device-updates-v1']:
                        if marker not in dex:raise RuntimeError('Native customer feature missing: '+marker.decode())
                    catalog=json.loads(z.read('assets/petalix/streaming-services.json'))
                    assert [f['title'] for f in catalog[0]['folders']]==['Netflix','Prime Video','Disney+','Hulu','HBO Max','Apple TV','Peacock','Paramount+','BritBox']
                    bundle=json.loads(z.read('assets/petalix2/service-media-bundle.json'))
                    for entry in [*bundle['media'].values(),*bundle['logos'].values()]:
                        assert hashlib.sha256(z.read('assets/'+entry['assetPath'])).hexdigest()==entry['sha256']
                    intro=json.loads(z.read('assets/petalix/britbox-intro/manifest.json'))
                    if not intro.get('officialBritBoxIdent') or not intro.get('hasAudio'):
                        raise RuntimeError('BritBox animation and sound source missing')
                    if not z.read('assets/petalix/apple-current.svg'):
                        raise RuntimeError('Current Apple TV artwork missing')
                    for name,entry in intro['assets'].items():assert hashlib.sha256(z.read('assets/petalix/britbox-intro/'+name)).hexdigest()==entry['sha256']
                meta.update(testOnly=True,recipeRevision=recipe,supportsNativePanelPlaylist=True,supportsFavoritesBackup=True,supportsAllSettings=True,supportsPanelPenguPlay=False,supportsPenguPlay=False,supportsServiceHubs=True,supportsServicesFirst=True,supportsDeviceUpdates=True,notes='Signed Petalix native 13.1 customer-update candidate. Uses the existing Petalix package, signing certificate and saved activation. Includes panel settings delivery with apply receipts, per-profile favorites backup/restore, stable favorite identities, the curated panel lineup, sports groups, a one-time ZIP suggestion with local stations in Settings, a skippable first-run guide, and nine streaming services with intros. Prepared for owner testing. Customer send requires the panel test approval and a separate Send updates action.')
            if latest_native:
                with zipfile.ZipFile(apk) as verified_apk:
                    verified_dex=b''.join(verified_apk.read(n) for n in verified_apk.namelist() if re.fullmatch(r'classes\d*\.dex',n))
                    if not glass and b'PetalixHomeHeader' in verified_dex:
                        raise RuntimeError('The removed Home top menu is still present')
                    for marker in [b'petalixVodFirstStreams',b'balancedPetalixStream',b'PetalixPlaybackRecovery',b'petalixStartupChoice',b'guide-only-feeds-v1',b'petalixShowGuideFeed',b'petalixHomeLiveCollection',b'finishPetalixVodLoad',b'petalixSoftwareAv1Recovery',b'Make yourself at home.',b'petalixSportsChannelSignature',b'petalixActiveManagedValues',b'petalixBoundRawValues']:
                        if (not glass or marker != b'petalixHomeLiveCollection') and marker not in verified_dex:
                            raise RuntimeError('Navigation and focus repair missing: '+marker.decode())
                    if glass:
                        markers = (b'petalix-guide-logo', b'petalix-guide-art')
                        if not glass_baseline_4172():
                            if b'Browse Live TV' in verified_dex:
                                raise RuntimeError('The Home Live TV category shelf is still present')
                            markers += (b'petalix_better_posters_v1', b'Live TV Guide')
                        for marker in markers:
                            if marker not in verified_dex:
                                raise RuntimeError('Guide art loading missing: ' + marker.decode())
                meta.update(
                    supportsPanelPenguPlay=True,
                    supportsPenguPlay=True,
                    notes='Petalix universal ARM Android TV customer-update candidate on Nuvio + IPTV 1.1.0-beta.13.2. '
                          'Preserves panel activation, managed VOD playback, the Petalix Home, ZIP locals and Sports. A simple centered welcome replaces contact/payment QRs with subtle branding and one Continue action. '
                          'Uses the existing native sidebar with no added top menu or separate Movies/TV Shows views. Home streaming-service tiles and Popular/Trending shelves use provider VOD first and Pengu Play as fallback after the provider lookup finishes. '
                          'Pengu fallback prefers ordinary 1080p links over heavy 4K/remux links. Manual source selection and configured quality filters are respected. Native Home focus now tracks Live TV shortcuts and streaming-service hero titles, with separate rows and changing backdrops. VOD import failures stay visible with a Retry action and movies appear before series finish importing. Hardware video decoders remain first, with one startup MPV recovery for Libgav1 AV1 initialization failures. One ZIP-selected locals group and panel-controlled movie/show trailer previews. Home/Guide/last-channel startup, remembered guide focus and clear playback recovery actions. Keeps alternate feeds available behind a compact guide, with major sports networks in the guide and event feeds in the Sports Hub. '
                          'Sports Hub rematches renamed provider events without changing stream identities or saved favorites. Customer send remains a separate action after owner testing.'
                )
            if glass:
                meta.update(
                    upstreamTag='1.2.0-beta.2.1 · BetterPosters',
                    upstreamCommit='f3fcb2aebd1b44a02f63f56715712fbdee11e5f6',
                    petalixRecipeCommit='9572757193b34a2354f3624e594766893d9236e2',
                    notes='Petalix OTA candidate for owner review for the existing Android TV package. '
                          'BetterPosters, Live TV Guide startup focus, Sports Hub event artwork, service backdrops, '
                          'and the removal of Browse Live TV from Home. Preserves activation, '
                          'managed playlists, favorites, Sports Hub, and targeted device updates. '
                          'Stage for owner review and use Send updates after testing.',
                )
            if glass_baseline_4172():
                meta.update(
                    upstreamTag='1.2.0-beta.2.1 · 4172 baseline',
                    petalixRecipeCommit='6ca38d5705078a7f71602ba1af22900c6dad4d1a',
                    notes='Customer-signed Petalix build using the working 4172 guide source. '
                          'Includes the customer package and panel update integration. '
                          'Stage for owner review and verify installation and playback on a TV before rollout.',
                )
            (out/(brand+'-release.json')).write_text(json.dumps(meta,indent=2)+'\n')
    if glass:
        corresponding_source = list(artifacts.rglob('openvpn2-corresponding-source.tar.gz'))
        if len(corresponding_source) != 1:
            raise RuntimeError('OpenVPN corresponding source is required for the guide candidate.')
        shutil.copyfile(corresponding_source[0], out / corresponding_source[0].name)
    tag='panel-'+item['id'];assets=[str(p) for p in out.iterdir()]
    notes=out/'release-notes.md';notes.write_text('STCC and Petalix builds from upstream commit '+item['source']['sha']+'.\n\nThese builds are prepared for testing. Deploy each service from the shared panel when ready. Matching GPL source archives are included.\n')
    existing=subprocess.run(['gh','release','view',tag,'--repo',REPOSITORY,'--json','id'],capture_output=True,text=True)
    if existing.returncode==0:raise RuntimeError('This build release already exists. Verify its state before retrying publication.')
    run(['gh','release','create',tag,'--repo',REPOSITORY,'--title','STCC + Petalix · '+(item['source']['tag'] or item['source']['sha'][:10]),'--notes-file',notes,'--prerelease',*assets])
    release=json.loads(run(['gh','api','repos/'+REPOSITORY+'/releases/tags/'+tag],capture_output=True,text=True).stdout)
    if petalix_only and not native:
        # The paired panel request remains incomplete because STCC was explicitly deferred.
        # Publish the verified Petalix prerelease without offering a customer update.
        panel('failed',{'id':item['id'],'error':'Petalix-only signed test APK published for manual testing: '+release['html_url']+'. STCC deferred; the paired panel request is not complete.'})
        print('Petalix signed test APK published: '+release['html_url'],flush=True)
        return
    panel('complete',{'id':item['id'],'release':release,'metadata':{brand:json.loads((out/(brand+'-release.json')).read_text()) for brand in (['petalix'] if native else ['petalix','stcc'])}})
    print('Both signed builds were published for review. Customer deployment remains a separate panel action.')
def recover():
    identifier=os.environ.get('RECOVER_BUILD_ID','')
    if not re.fullmatch(r'[a-f0-9-]{36}',identifier):raise RuntimeError('Choose the exact completed panel build identifier.')
    tag='panel-'+identifier
    release=json.loads(run(['gh','api','repos/'+REPOSITORY+'/releases/tags/'+tag],capture_output=True,text=True).stdout)
    tools=android_tools()
    with tempfile.TemporaryDirectory(prefix='verify-published-') as directory:
        root=pathlib.Path(directory)
        run(['gh','release','download',tag,'--repo',REPOSITORY,'--dir',root,'--pattern','*-release.json','--pattern','*.apk'])
        metadata={brand:json.loads((root/(brand+'-release.json')).read_text()) for brand in ['petalix','stcc']}
        for brand,meta in metadata.items():
            name=meta['assetName']
            if pathlib.Path(name).name!=name:raise RuntimeError('Invalid APK filename')
            apk=root/name
            if apk.stat().st_size!=meta['sizeBytes'] or hashlib.sha256(apk.read_bytes()).hexdigest()!=meta['sha256']:raise RuntimeError('Published APK checksum mismatch')
            verify_certificate(run([tools/'apksigner','verify','--print-certs',apk],capture_output=True,text=True).stdout.lower())
            info=run([tools/'aapt','dump','badging',apk],capture_output=True,text=True).stdout
            if not all(v in info for v in ["name='"+meta['packageName']+"'","versionCode='"+str(meta['versionCode'])+"'","versionName='"+meta['versionName']+"'"]):raise RuntimeError('Published app identity mismatch')
        panel('recover',{'id':identifier,'release':release,'metadata':metadata})
    print('Both published APK signatures and checksums verified. Panel downloads and build status restored.')
def sync_current():
    tag='panel-current-7.5'
    found=subprocess.run(['gh','release','view',tag,'--repo',REPOSITORY,'--json','id'],capture_output=True,text=True)
    if found.returncode==0:
        print('Current signed builds are already registered.');return
    sources={'petalix':('Petalix',207502,'com.petalix.iptv.preview','b3fbfcbb73708a51e3a6222e35b520d52c9970a68a3ae6d07ec68af8c530b8c0',141680180,'fb9383b8078cd82b9271c8ca0474329a032e6e055fc91f35300a47e50eb79a77'),
             'stcc':('STCC',207501,'com.stcc.iptv','42d809f3b127e8986e9673cf9136eae2cd7be3bf8b147bf409b9d01c67579642',142256532,'af42529c12a412e7f47dee89b02cc43a5e80d880447c2071f3002eed0b82b3dd')}
    out=pathlib.Path('current-release');out.mkdir(exist_ok=True);tools=android_tools()
    for brand,(label,number,package,expected,size,source_sha) in sources.items():
        for kind in ['apk','source']:
            original=label+'-7.5-Controls-'+('Preview.apk' if kind=='apk' else 'Source.zip')
            destination=out/(label+'-'+str(number)+('.apk' if kind=='apk' else '-Source.zip'))
            req=urllib.request.Request(ORIGIN+'/downloads/'+original,headers={'User-Agent':'Mozilla/5.0 STCC-Petalix-Builder/1.0'})
            with urllib.request.urlopen(req,timeout=180) as response,destination.open('wb') as target:shutil.copyfileobj(response,target)
            actual=hashlib.sha256(destination.read_bytes()).hexdigest()
            if actual!=(expected if kind=='apk' else source_sha):raise RuntimeError('Current '+brand+' '+kind+' checksum mismatch')
        apk=out/(label+'-'+str(number)+'.apk')
        verified=run([tools/'apksigner','verify','--print-certs',apk],capture_output=True,text=True).stdout.lower()
        verify_certificate(verified)
        info=run([tools/'aapt','dump','badging',apk],capture_output=True,text=True).stdout
        version='1.1.0-'+brand+'.7.5-controls1'
        if not all(v in info for v in ["name='"+package+"'","versionCode='"+str(number)+"'","versionName='"+version+"'"]):raise RuntimeError('Current app identity mismatch')
        meta={'supportsDeviceUpdates':True,'packageName':package,'certificateSha256':CERTIFICATE,'versionCode':number,'versionName':version,'sha256':expected,'sizeBytes':size,'minSdk':24,'assetName':apk.name,'sourceAssetName':label+'-'+str(number)+'-Source.zip','upstreamTag':'1.1.0-beta.7.5','upstreamCommit':'39aa0cd17a417497d1e6a77479a12fa21bdc0f5c','notes':'Current verified '+label+' build. 277 shared panel settings and options. Matching GPL source included.'}
        (out/(brand+'-release.json')).write_text(json.dumps(meta,indent=2)+'\n')
    assets=[str(p) for p in out.iterdir()]
    notes=out/'notes.md';notes.write_text('Current STCC and Petalix builds, with their original verified signatures and matching GPL source. Publishing this GitHub release does not offer an update to customers; deploy each service from the shared panel when ready.\n')
    run(['gh','release','create',tag,'--repo',REPOSITORY,'--title','STCC + Petalix · current 7.5 builds','--notes-file',notes,'--prerelease',*assets])
    print('Current signed builds registered for panel deployment.')
if __name__=='__main__':
    if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*',REPOSITORY):raise RuntimeError('Run this workflow from the dedicated panel build repository.')
    {'claim':claim,'defaults':defaults,'sign':sign_and_release,'failed':fail,'sync-current':sync_current,'recover':recover}[sys.argv[1]]()
