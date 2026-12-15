using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Animations;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace BlackwoodHouse.Editor
{
    public static partial class VisualSliceBuilder
    {
        private const string ScenePath = "Assets/Scenes/VisualSlice.unity";
        private const string PolyRoot = "Assets/ThirdParty/PolyHaven";
        private const string PeopleRoot = "Assets/ThirdParty/PeopleSansPeople";
        private const string GeneratedRoot = "Assets/Generated";
        private const string MaterialRoot = GeneratedRoot + "/Materials";
        private static readonly Dictionary<string, Material> Materials = new Dictionary<string, Material>();

        [MenuItem("Blackwood House/Build Visual Slice")]
        public static void Build()
        {
            EnsureFolder("Assets", "Scenes");
            EnsureFolder("Assets", "Generated");
            EnsureFolder(GeneratedRoot, "Materials");
            EnsureFolder(MaterialRoot, "Maps");
            Materials.Clear();

            PlayerSettings.productName = "Blackwood House - Visual Slice";
            PlayerSettings.companyName = "Pratham Kapoor";
            PlayerSettings.colorSpace = ColorSpace.Linear;
            PlayerSettings.defaultScreenWidth = 1280;
            PlayerSettings.defaultScreenHeight = 720;
            PlayerSettings.fullScreenMode = FullScreenMode.Windowed;
            PlayerSettings.runInBackground = true;
            ConfigureRenderPipeline();

            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            RenderSettings.skybox = null;
            RenderSettings.ambientMode = AmbientMode.Flat;
            RenderSettings.ambientLight = new Color(0.16f, 0.18f, 0.23f);
            RenderSettings.ambientIntensity = 0.65f;
            RenderSettings.fog = true;
            RenderSettings.fogMode = FogMode.ExponentialSquared;
            RenderSettings.fogColor = new Color(0.055f, 0.065f, 0.08f);
            RenderSettings.fogDensity = 0.006f;

            BuildArchitecture();
            BuildProps();
            BuildLightingAndVolume();
            GameObject player = BuildPlayer();
            BuildCamera(player.transform);
            BuildEnemyEncounter();
            BuildProgression(player);
            BuildMansionExpansion();
            BuildSafeRoomKeyGate(player);
            MainMenuBuilder.Build();

            EditorSceneManager.SaveScene(UnityEngine.SceneManagement.SceneManager.GetActiveScene(), ScenePath);
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh();
            Debug.Log("BLACKWOOD_VISUAL_SLICE_BUILT " + ScenePath);
        }

        private static void ConfigureRenderPipeline()
        {
            var pipeline = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>("Assets/Settings/PC_RPAsset.asset");
            if (pipeline != null)
            {
                pipeline.shadowDistance = 45f;
                pipeline.msaaSampleCount = 2;
                pipeline.renderScale = 1f;
                GraphicsSettings.defaultRenderPipeline = pipeline;
                QualitySettings.renderPipeline = pipeline;
            }
        }

        private static void EnsureFolder(string parent, string name)
        {
            string path = parent + "/" + name;
            if (!AssetDatabase.IsValidFolder(path))
                AssetDatabase.CreateFolder(parent, name);
        }

        private static string AssetPath(string path) => path.Replace('\\', '/');

        private static string FindMap(string directory, params string[] alternatives)
        {
            if (!Directory.Exists(directory))
                return null;
            string[] files = Directory.GetFiles(directory, "*", SearchOption.TopDirectoryOnly);
            foreach (string alternative in alternatives)
            {
                string match = files.FirstOrDefault(path =>
                    Path.GetFileName(path).ToLowerInvariant().Contains(alternative) &&
                    !path.EndsWith(".meta", System.StringComparison.OrdinalIgnoreCase));
                if (match != null)
                    return AssetPath(match);
            }
            return null;
        }

        private static Texture2D PrepareTexture(string path, bool normal = false, bool data = false)
        {
            if (string.IsNullOrEmpty(path))
                return null;
            path = AssetPath(path);
            var importer = AssetImporter.GetAtPath(path) as TextureImporter;
            if (importer != null)
            {
                importer.textureType = normal ? TextureImporterType.NormalMap : TextureImporterType.Default;
                importer.sRGBTexture = !normal && !data;
                importer.isReadable = data;
                importer.mipmapEnabled = true;
                importer.maxTextureSize = Mathf.Min(importer.maxTextureSize, 2048);
                importer.SaveAndReimport();
            }
            return AssetDatabase.LoadAssetAtPath<Texture2D>(path);
        }

        private static Texture2D PackMetallicSmoothness(string id, string roughPath, string metalPath)
        {
            if (roughPath == null && metalPath == null)
                return null;
            string path = MaterialRoot + "/Maps/" + id + "_MetallicSmoothness.png";
            if (File.Exists(path) &&
                (roughPath == null || File.GetLastWriteTimeUtc(roughPath) <= File.GetLastWriteTimeUtc(path)) &&
                (metalPath == null || File.GetLastWriteTimeUtc(metalPath) <= File.GetLastWriteTimeUtc(path)))
                return AssetDatabase.LoadAssetAtPath<Texture2D>(path);
            Texture2D rough = PrepareTexture(roughPath, data: true);
            Texture2D metal = PrepareTexture(metalPath, data: true);
            int width = rough != null ? rough.width : metal.width;
            int height = rough != null ? rough.height : metal.height;
            Color[] roughPixels = rough != null ? rough.GetPixels() : null;
            Color[] metalPixels = metal != null && metal.width == width && metal.height == height ? metal.GetPixels() : null;
            var pixels = new Color[width * height];
            for (int i = 0; i < pixels.Length; i++)
            {
                float metallic = metalPixels != null ? metalPixels[i].r : 0f;
                float smoothness = roughPixels != null ? 1f - roughPixels[i].r : 0.5f;
                pixels[i] = new Color(metallic, 0f, 0f, smoothness);
            }

            var packed = new Texture2D(width, height, TextureFormat.RGBA32, true, true);
            packed.SetPixels(pixels);
            packed.Apply();
            File.WriteAllBytes(path, packed.EncodeToPNG());
            Object.DestroyImmediate(packed);
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport);
            var importer = AssetImporter.GetAtPath(path) as TextureImporter;
            if (importer != null)
            {
                importer.sRGBTexture = false;
                importer.alphaIsTransparency = false;
                importer.SaveAndReimport();
            }
            return AssetDatabase.LoadAssetAtPath<Texture2D>(path);
        }

        private static Material CreateSurfaceMaterial(string id, string directory, bool architectural = false)
        {
            string diffuse = FindMap(directory, "diffuse", "diff", "col_1");
            string normal = FindMap(directory, "normal_gl", "nor_gl");
            string rough = FindMap(directory, "roughness", "rough");
            string metal = FindMap(directory, "metallic", "metal");
            string ao = FindMap(directory, "ambientocclusion", "_ao_", "ao.");
            string height = null; // Primitive architectural UVs smear with parallax at grazing angles.

            Texture2D packed = PackMetallicSmoothness(id, rough, metal);
            Texture2D baseMap = PrepareTexture(diffuse);
            Texture2D normalMap = PrepareTexture(normal, normal: true);
            Texture2D occlusion = PrepareTexture(ao, data: true);
            Texture2D heightMap = PrepareTexture(height, data: true);

            string path = MaterialRoot + "/" + (architectural ? "Architecture_" : "Model_") + id + ".mat";
            AssetDatabase.DeleteAsset(path);
            var material = new Material(Shader.Find("Universal Render Pipeline/Lit")) { name = Path.GetFileNameWithoutExtension(path) };
            material.SetTexture("_BaseMap", baseMap);
            material.SetColor("_BaseColor", Color.white);
            material.SetFloat("_ScreenSpaceReflections", 0f);
            material.SetFloat("_Metallic", 0f);
            material.SetFloat("_Smoothness", packed == null ? 0.42f : architectural ? 0.42f : 0.6f);
            if (normalMap != null)
            {
                material.SetTexture("_BumpMap", normalMap);
                material.EnableKeyword("_NORMALMAP");
            }
            if (packed != null)
            {
                material.SetTexture("_MetallicGlossMap", packed);
                material.SetFloat("_GlossMapScale", architectural ? 0.42f : 0.6f);
                material.EnableKeyword("_METALLICSPECGLOSSMAP");
            }
            if (occlusion != null)
            {
                material.SetTexture("_OcclusionMap", occlusion);
                material.EnableKeyword("_OCCLUSIONMAP");
            }
            if (heightMap != null)
            {
                material.SetTexture("_ParallaxMap", heightMap);
                material.SetFloat("_Parallax", 0.018f);
                material.EnableKeyword("_PARALLAXMAP");
            }
            AssetDatabase.CreateAsset(material, path);
            return material;
        }

        private static Material ModelMaterial(string id)
        {
            if (Materials.TryGetValue(id, out Material cached))
                return cached;
            Material material = CreateSurfaceMaterial(id, PolyRoot + "/" + id + "/textures");
            Materials.Add(id, material);
            return material;
        }

        private static Material ModelSlotMaterial(string id, Material source)
        {
            if (source == null)
                return ModelMaterial(id);
            string slot = source.name.ToLowerInvariant();
            bool glass = slot.Contains("glass");
            bool flame = slot.Contains("flame");
            if (!glass && !flame && !slot.Contains("transparent") && !slot.Contains("alpha"))
                return ModelMaterial(id);

            string key = id + ":slot:" + source.name;
            if (Materials.TryGetValue(key, out Material cached))
                return cached;
            string safeName = source.name.Replace('/', '_').Replace('\\', '_').Replace(':', '_');
            string path = MaterialRoot + "/Model_" + id + "_" + safeName + ".mat";
            AssetDatabase.DeleteAsset(path);
            var material = new Material(Shader.Find("Universal Render Pipeline/Lit")) { name = id + "_" + safeName };
            Texture texture = null;
            foreach (string property in new[] { "_BaseMap", "_MainTex", "_EmissionMap" })
            {
                if (source.HasProperty(property) && source.GetTexture(property) != null)
                {
                    texture = source.GetTexture(property);
                    break;
                }
            }
            Color tint = Color.white;
            if (source.HasProperty("_BaseColor"))
                tint = source.GetColor("_BaseColor");
            else if (source.HasProperty("_Color"))
                tint = source.GetColor("_Color");
            if (glass)
                tint.a = 0.3f;
            material.SetTexture("_BaseMap", texture);
            material.SetColor("_BaseColor", tint);
            material.SetFloat("_Surface", 1f);
            material.SetFloat("_Blend", 0f);
            material.SetFloat("_ZWrite", 0f);
            material.SetFloat("_SrcBlend", 5f);
            material.SetFloat("_DstBlend", 10f);
            material.SetFloat("_SrcBlendAlpha", 1f);
            material.SetFloat("_DstBlendAlpha", 10f);
            material.SetFloat("_Smoothness", glass ? 0.85f : 0.2f);
            material.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
            material.EnableKeyword("_ALPHABLEND_ON");
            material.SetShaderPassEnabled("ShadowCaster", false);
            material.renderQueue = (int)RenderQueue.Transparent;
            if (flame)
            {
                material.EnableKeyword("_EMISSION");
                material.SetTexture("_EmissionMap", texture);
                material.SetColor("_EmissionColor", new Color(1f, 0.38f, 0.06f) * 2.5f);
            }
            AssetDatabase.CreateAsset(material, path);
            Materials.Add(key, material);
            return material;
        }

        private static Material ArchitectureMaterial(string id)
        {
            string key = "architecture:" + id;
            if (Materials.TryGetValue(key, out Material cached))
                return cached;
            Material material = CreateSurfaceMaterial(id, PolyRoot + "/" + id, architectural: true);
            Materials.Add(key, material);
            return material;
        }

        private static Material SolidMaterial(string name, Color color, float smoothness = 0.4f, float metallic = 0f)
        {
            string key = "solid:" + name;
            if (Materials.TryGetValue(key, out Material cached))
                return cached;
            string path = MaterialRoot + "/" + name + ".mat";
            AssetDatabase.DeleteAsset(path);
            var material = new Material(Shader.Find("Universal Render Pipeline/Lit")) { name = name };
            material.SetColor("_BaseColor", color);
            material.SetFloat("_Smoothness", smoothness);
            material.SetFloat("_Metallic", metallic);
            AssetDatabase.CreateAsset(material, path);
            Materials.Add(key, material);
            return material;
        }

        private static Material EmissiveMaterial(string name, Color color, float intensity)
        {
            Material material = SolidMaterial(name, color, 0.25f);
            material.EnableKeyword("_EMISSION");
            material.SetColor("_EmissionColor", color * intensity);
            return material;
        }

        private static GameObject Cube(string name, Transform parent, Vector3 position, Vector3 size, Material material,
            bool collision = true, Quaternion? rotation = null)
        {
            var gameObject = GameObject.CreatePrimitive(PrimitiveType.Cube);
            gameObject.name = name;
            gameObject.transform.SetParent(parent, false);
            gameObject.transform.localPosition = position;
            gameObject.transform.localRotation = rotation ?? Quaternion.identity;
            gameObject.transform.localScale = size;
            gameObject.GetComponent<MeshRenderer>().sharedMaterial = material;
            if (!collision)
                Object.DestroyImmediate(gameObject.GetComponent<BoxCollider>());
            GameObjectUtility.SetStaticEditorFlags(gameObject, StaticEditorFlags.BatchingStatic | StaticEditorFlags.OccluderStatic | StaticEditorFlags.OccludeeStatic);
            return gameObject;
        }

        private static GameObject Cylinder(string name, Transform parent, Vector3 position, Vector3 size, Material material,
            Quaternion? rotation = null, bool collision = true)
        {
            var gameObject = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            gameObject.name = name;
            gameObject.transform.SetParent(parent, false);
            gameObject.transform.localPosition = position;
            gameObject.transform.localRotation = rotation ?? Quaternion.identity;
            gameObject.transform.localScale = new Vector3(size.x, size.y * 0.5f, size.z);
            gameObject.GetComponent<MeshRenderer>().sharedMaterial = material;
            if (!collision)
                Object.DestroyImmediate(gameObject.GetComponent<CapsuleCollider>());
            GameObjectUtility.SetStaticEditorFlags(gameObject, StaticEditorFlags.BatchingStatic | StaticEditorFlags.OccluderStatic | StaticEditorFlags.OccludeeStatic);
            return gameObject;
        }

        private static Bounds WorldBounds(GameObject gameObject)
        {
            Renderer[] renderers = gameObject.GetComponentsInChildren<Renderer>();
            if (renderers.Length == 0)
                return new Bounds(gameObject.transform.position, Vector3.one);
            Bounds bounds = renderers[0].bounds;
            for (int i = 1; i < renderers.Length; i++)
                bounds.Encapsulate(renderers[i].bounds);
            return bounds;
        }

        private static GameObject PlaceModel(string id, Vector3 bottomCenter, float yaw, float height,
            Transform parent = null, bool collision = true, Material overrideMaterial = null)
        {
            string path = PolyRoot + "/" + id + "/" + id + ".fbx";
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(path);
            if (prefab == null)
                throw new FileNotFoundException("Required model was not imported", path);
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, parent);
            instance.name = id;
            instance.transform.localPosition = Vector3.zero;
            instance.transform.localRotation = prefab.transform.localRotation * Quaternion.Euler(0f, yaw, 0f);
            instance.transform.localScale = prefab.transform.localScale;

            foreach (Renderer renderer in instance.GetComponentsInChildren<Renderer>())
            {
                Material[] sourceMaterials = renderer.sharedMaterials;
                var materials = new Material[sourceMaterials.Length];
                for (int i = 0; i < materials.Length; i++)
                    materials[i] = overrideMaterial != null ? overrideMaterial : ModelSlotMaterial(id, sourceMaterials[i]);
                renderer.sharedMaterials = materials;
            }

            Bounds bounds = WorldBounds(instance);
            if (bounds.size.y > 0.0001f)
                instance.transform.localScale *= height / bounds.size.y;
            bounds = WorldBounds(instance);
            if (bounds.size.x > 12f || bounds.size.z > 12f)
                throw new InvalidDataException($"Prop {id} exceeds architectural scale after normalization: {bounds.size}");
            Vector3 correction = bottomCenter - new Vector3(bounds.center.x, bounds.min.y, bounds.center.z);
            instance.transform.position += correction;

            if (collision)
            {
                foreach (MeshFilter filter in instance.GetComponentsInChildren<MeshFilter>())
                {
                    if (filter.sharedMesh == null)
                        continue;
                    var meshCollider = filter.gameObject.GetComponent<MeshCollider>();
                    if (meshCollider == null)
                        meshCollider = filter.gameObject.AddComponent<MeshCollider>();
                    meshCollider.sharedMesh = filter.sharedMesh;
                    meshCollider.convex = false;
                }
            }
            GameObjectUtility.SetStaticEditorFlags(instance, StaticEditorFlags.BatchingStatic | StaticEditorFlags.OccluderStatic | StaticEditorFlags.OccludeeStatic);
            return instance;
        }

        private static GameObject BuildPlayer()
        {
            var player = new GameObject("Player");
            player.layer = 2;
            var controller = player.AddComponent<CharacterController>();
            controller.height = 1.8f;
            controller.radius = 0.32f;
            controller.center = new Vector3(0f, 0.9f, 0f);
            controller.stepOffset = 0.35f;
            controller.slopeLimit = 46f;
            controller.skinWidth = 0.04f;

            Animator animator = BuildGawainCharacter(player.transform);
            animator.runtimeAnimatorController = CreateLocomotionController();
            animator.applyRootMotion = false;
            animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
            player.AddComponent<ThirdPersonMotor>();
            player.AddComponent<GameplayTelemetry>();
            player.transform.position = new Vector3(0.4f, 0.08f, -3.4f);
            return player;
        }

        private static AnimationClip CreateIdleClip(AnimationClip walkClip)
        {
            const string path = GeneratedRoot + "/Gawain_Idle.anim";
            AssetDatabase.DeleteAsset(path);
            var idle = new AnimationClip { frameRate = walkClip.frameRate, wrapMode = WrapMode.Loop };
            foreach (EditorCurveBinding binding in AnimationUtility.GetCurveBindings(walkClip))
            {
                AnimationCurve source = AnimationUtility.GetEditorCurve(walkClip, binding);
                if (source == null || source.length == 0)
                    continue;
                float value = source.keys[0].value;
                AnimationUtility.SetEditorCurve(idle, binding, new AnimationCurve(
                    new Keyframe(0f, value), new Keyframe(2f, value)));
            }
            idle.EnsureQuaternionContinuity();
            AssetDatabase.CreateAsset(idle, path);
            return idle;
        }

        private static RuntimeAnimatorController CreateLocomotionController()
        {
            const string path = GeneratedRoot + "/HumanLocomotion.controller";
            AssetDatabase.DeleteAsset(path);
            var controller = AnimatorController.CreateAnimatorControllerAtPath(path);
            controller.AddParameter("Speed", AnimatorControllerParameterType.Float);
            AnimatorStateMachine machine = controller.layers[0].stateMachine;
            AnimationClip walkClip = AssetDatabase.LoadAllAssetsAtPath(GawainRoot + "/Models/Gawain_RIG.fbx")
                .OfType<AnimationClip>().FirstOrDefault(clip => clip.name.Contains("Walk"));
            if (walkClip == null)
                throw new FileNotFoundException("Gawain walk clip was not imported");
            AnimationClip idleClip = CreateIdleClip(walkClip);
            AnimationClip runClip = walkClip;
            AnimatorState idle = machine.AddState("Idle");
            AnimatorState walk = machine.AddState("Walk");
            AnimatorState run = machine.AddState("Run");
            idle.motion = idleClip;
            walk.motion = walkClip;
            run.motion = runClip;
            run.speed = 1.35f;
            machine.defaultState = idle;
            Transition(idle, walk, "Speed", AnimatorConditionMode.Greater, 0.1f);
            Transition(walk, idle, "Speed", AnimatorConditionMode.Less, 0.1f);
            Transition(walk, run, "Speed", AnimatorConditionMode.Greater, 1.5f);
            Transition(run, walk, "Speed", AnimatorConditionMode.Less, 1.5f);
            Transition(run, idle, "Speed", AnimatorConditionMode.Less, 0.1f);
            return controller;
        }

        private static AnimationClip LoadClip(string path)
        {
            var clip = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().FirstOrDefault();
            if (clip == null)
                throw new FileNotFoundException("Required animation was not imported", path);
            return clip;
        }

        private static void Transition(AnimatorState from, AnimatorState to, string parameter,
            AnimatorConditionMode mode, float threshold)
        {
            AnimatorStateTransition transition = from.AddTransition(to);
            transition.hasExitTime = false;
            transition.duration = 0.16f;
            transition.AddCondition(mode, threshold, parameter);
        }

        private static void BuildCamera(Transform target)
        {
            var cameraObject = new GameObject("ThirdPersonCamera");
            cameraObject.tag = "MainCamera";
            var camera = cameraObject.AddComponent<Camera>();
            camera.fieldOfView = 58f;
            camera.nearClipPlane = 0.08f;
            camera.farClipPlane = 80f;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = new Color(0.015f, 0.02f, 0.03f);
            var additional = cameraObject.AddComponent<UniversalAdditionalCameraData>();
            additional.renderPostProcessing = true;
            additional.antialiasing = AntialiasingMode.FastApproximateAntialiasing;
            cameraObject.AddComponent<AudioListener>();
            var rig = cameraObject.AddComponent<ThirdPersonCameraRig>();
            target.GetComponent<ThirdPersonMotor>().Configure(camera, target.GetComponentInChildren<Animator>());
            BuildPlayerCombat(target, camera);
            rig.Configure(target);
            cameraObject.AddComponent<VisualSliceCapture>();
        }

        private static Light PointLight(string name, Vector3 position, Color color, float intensity, float range)
        {
            var gameObject = new GameObject(name);
            gameObject.transform.position = position;
            var light = gameObject.AddComponent<Light>();
            light.type = LightType.Point;
            light.color = color;
            light.intensity = intensity;
            light.range = range;
            light.shadows = LightShadows.Soft;
            light.shadowBias = 0.035f;
            light.shadowNormalBias = 0.25f;
            return light;
        }

        private static void BuildLightingAndVolume()
        {
            var moonObject = new GameObject("ColdMoonlight");
            moonObject.transform.rotation = Quaternion.Euler(38f, -28f, 0f);
            var moon = moonObject.AddComponent<Light>();
            moon.type = LightType.Directional;
            moon.color = new Color(0.48f, 0.59f, 0.78f);
            moon.intensity = 0.08f;
            moon.shadows = LightShadows.Soft;

            Color warm = new Color(1f, 0.68f, 0.36f);
            PointLight("HallChandelierWarm", new Vector3(0f, 3.35f, 0f), warm, 6.5f, 10f);
            PointLight("HallEntranceLamp", new Vector3(2.8f, 2.2f, -5.4f), warm, 3f, 6f);
            PointLight("HallPortraitFill", new Vector3(0.4f, 2.0f, -1.4f), new Color(1f, 0.78f, 0.58f), 3f, 4f);
            PointLight("HallColdLanding", new Vector3(-3.5f, 4.1f, 3.4f), new Color(0.4f, 0.56f, 0.85f), 2.5f, 7f);
            PointLight("DiningChandelierWarm", new Vector3(11f, 2.45f, 2f), warm, 6f, 8f);
            PointLight("DiningFireGlow", new Vector3(14.6f, 0.8f, 2f), new Color(1f, 0.32f, 0.08f), 2.2f, 4f);
            var encounterBounce = PointLight("DiningEncounterBounce", new Vector3(8.2f, 2.1f, 5.4f), new Color(1f, 0.72f, 0.48f), 2.4f, 6f);
            encounterBounce.shadows = LightShadows.None;
            PointLight("CorridorLampNear", new Vector3(0.8f, 2.1f, 8.7f), warm, 2.6f, 4f);
            PointLight("CorridorLampFar", new Vector3(-0.8f, 2.1f, 11.5f), warm, 2f, 3.5f);

            const string profilePath = GeneratedRoot + "/VisualSliceVolume.asset";
            AssetDatabase.DeleteAsset(profilePath);
            var profile = ScriptableObject.CreateInstance<VolumeProfile>();
            AssetDatabase.CreateAsset(profile, profilePath);
            var tone = profile.Add<Tonemapping>(true);
            tone.mode.overrideState = true;
            tone.mode.value = TonemappingMode.ACES;
            var color = profile.Add<ColorAdjustments>(true);
            color.postExposure.overrideState = true;
            color.postExposure.value = 0f;
            color.contrast.overrideState = true;
            color.contrast.value = 12f;
            color.saturation.overrideState = true;
            color.saturation.value = -6f;
            var bloom = profile.Add<Bloom>(true);
            bloom.intensity.overrideState = true;
            bloom.intensity.value = 0.16f;
            bloom.threshold.overrideState = true;
            bloom.threshold.value = 1.1f;
            var vignette = profile.Add<Vignette>(true);
            vignette.intensity.overrideState = true;
            vignette.intensity.value = 0.16f;
            var reflections = profile.Add<ScreenSpaceReflectionVolumeSettings>(true);
            reflections.mode.overrideState = true;
            reflections.mode.value = ScreenSpaceReflectionVolumeSettings.ReflectionMode.Disabled;
            foreach (VolumeComponent component in profile.components)
                AssetDatabase.AddObjectToAsset(component, profile);
            EditorUtility.SetDirty(profile);
            var volumeObject = new GameObject("AtmosphereVolume");
            var volume = volumeObject.AddComponent<Volume>();
            volume.isGlobal = true;
            volume.sharedProfile = profile;
        }
    }
}
