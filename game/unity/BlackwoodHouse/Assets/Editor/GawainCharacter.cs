using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;

namespace BlackwoodHouse.Editor
{
    public static partial class VisualSliceBuilder
    {
        private const string GawainRoot = "Assets/ThirdParty/Gawain";

        private static Animator BuildGawainCharacter(Transform parent)
        {
            string rigPath = GawainRoot + "/Models/Gawain_RIG.fbx";
            var importer = AssetImporter.GetAtPath(rigPath) as ModelImporter;
            if (importer == null)
                throw new FileNotFoundException("Gawain rig importer is unavailable", rigPath);
            importer.animationType = ModelImporterAnimationType.Generic;
            importer.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
            importer.importAnimation = true;
            importer.SaveAndReimport();

            Avatar avatar = AssetDatabase.LoadAllAssetsAtPath(rigPath).OfType<Avatar>().FirstOrDefault();
            if (avatar == null || !avatar.isValid)
                throw new InvalidDataException("Gawain Generic avatar is invalid");

            string prefabPath = GawainRoot + "/Prefabs/Gawain.prefab";
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath);
            if (prefab == null)
                throw new FileNotFoundException("Gawain character prefab was not imported", prefabPath);
            var model = (GameObject)PrefabUtility.InstantiatePrefab(prefab, parent);
            model.name = "GawainHuman";
            model.transform.localPosition = Vector3.zero;
            model.transform.localRotation = Quaternion.identity;
            model.transform.localScale = Vector3.one;

            foreach (Transform child in model.GetComponentsInChildren<Transform>(true))
            {
                GameObjectUtility.RemoveMonoBehavioursWithMissingScript(child.gameObject);
                if (child.name.Contains("Suitcase"))
                    child.gameObject.SetActive(false);
            }
            var materialIssues = new List<string>();
            foreach (Renderer renderer in model.GetComponentsInChildren<Renderer>())
            {
                Material[] sourceMaterials = renderer.sharedMaterials;
                var materials = new Material[sourceMaterials.Length];
                for (int i = 0; i < materials.Length; i++)
                {
                    try
                    {
                        materials[i] = GawainMaterial(sourceMaterials[i], renderer.name);
                    }
                    catch (InvalidDataException exception)
                    {
                        materialIssues.Add(exception.Message);
                    }
                }
                renderer.sharedMaterials = materials;
            }
            if (materialIssues.Count > 0)
                throw new InvalidDataException(string.Join(" | ", materialIssues));

            Bounds bounds = WorldBounds(model);
            if (bounds.size.y < 0.1f)
                throw new InvalidDataException("Gawain renderer bounds are empty");
            model.transform.localScale *= 1.8f / bounds.size.y;
            bounds = WorldBounds(model);
            Vector3 alignment = parent.position - new Vector3(bounds.center.x, bounds.min.y, bounds.center.z);
            model.transform.position += alignment;

            var animator = model.GetComponentInChildren<Animator>();
            if (animator == null)
                animator = model.AddComponent<Animator>();
            animator.avatar = avatar;
            return animator;
        }

        private static Material GawainMaterial(Material source, string rendererName)
        {
            string key = source == null ? "gawain:null:" + rendererName : "gawain:" + source.name;
            if (Materials.TryGetValue(key, out Material cached))
                return cached;

            string name = source == null ? string.Empty : source.name.ToLowerInvariant();
            Material material;
            if (source == null && rendererName.StartsWith("Backplane", System.StringComparison.OrdinalIgnoreCase))
            {
                material = GawainUrp("Gawain_eye_backplane", "Material_Eyes", "Gawain_eyes_Albedo.tif",
                    "Gawain_eyes_Normal.tif", 0.7f);
            }
            else if (source == null)
            {
                throw new InvalidDataException("Gawain renderer has a missing material slot on " + rendererName);
            }
            else if (name == "lit" && rendererName.Contains("blur", System.StringComparison.OrdinalIgnoreCase))
            {
                material = GawainUrp("Gawain_eye_blur", "Material_Eyes", "Gawain_lacrima_Blur_mask.tif",
                    "Gawain_lacrima_Normal.tif", 0.85f, transparent: true);
            }
            else if (name.Contains("stubble") || name.Contains("brows") || name.Contains("lashes"))
            {
                string folder = name.Contains("brows") ? "Gawain_brows" : name.Contains("lashes") ? "Gawain_lashes" : "Gawain_stubble_hair";
                material = GawainUrp(source.name, "Material_Hair", folder + "_Albedo.tif", folder + "_Normal.tif", 0.25f, alpha: true);
            }
            else if (name.Contains("lacrima") || name.Contains("tearline"))
            {
                material = GawainUrp(source.name, "Material_Eyes", null, "Gawain_lacrima_Normal.tif", 0.9f, transparent: true);
            }
            else if (name.Contains("eyes"))
            {
                material = GawainUrp(source.name, "Material_Eyes", "Gawain_eyes_Albedo.tif", "Gawain_eyes_Normal.tif", 0.88f);
            }
            else if (name.Contains("teeth") || name.Contains("tongue"))
            {
                string part = name.Contains("tongue") ? "tongue" : "teeth";
                string normal = part == "tongue" ? "Gawain_tongue_Normal_Detail.tif" : "Gawain_teeth_Normal.tif";
                material = GawainUrp(source.name, "Material_Teeth", "Gawain_" + part + "_Albedo.tif", normal, 0.48f);
            }
            else if (name.Contains("face"))
            {
                material = GawainUrp(source.name, "Material_Skin", "Gawain_face_Albedo.tif", "Gawain_face_Normal.tif", 0.38f);
            }
            else if (name.Contains("shirt") || name.Contains("jacket"))
            {
                material = GawainUrp(source.name, "Material_Body", "Gawain_Shirt_Albedo_02.jpg", "Gawain_Shirt_Normal_02.jpg", 0.36f);
            }
            else if (name.Contains("pants"))
            {
                material = GawainUrp(source.name, "Material_Body", "Gawain_Pants_Albedo.jpg", "Gawain_Pants_Normal.jpg", 0.4f);
            }
            else if (name.Contains("shoes"))
            {
                material = GawainUrp(source.name, "Material_Body", "Gawain_Shoes_Albedo.tif", "Gawain_Shoes_Normal.tif", 0.34f);
            }
            else if (name.Contains("gauntlet"))
            {
                material = GawainUrp(source.name, "Material_Body", "Gawain_Gauntlet_Albedo.jpg", "Gawain_Gauntlet_Normal.jpg", 0.4f);
            }
            else if (name.Contains("bag") || name.Contains("holster") || name.Contains("belt"))
            {
                material = GawainUrp(source.name, "Material_Body", "Gawain_Bag_and_Holster_Albedo.jpg", "Gawain_Bag_and_Holster_Normal.jpg", 0.38f);
            }
            else if (name.Contains("arms") || name.Contains("skin"))
            {
                material = GawainUrp(source.name, "Material_Body", "Gawain_Arms_Albedo.tif", "Gawain_Arms_normals.jpg", 0.4f);
            }
            else
            {
                throw new InvalidDataException("Unmapped Gawain material: " + source.name + " on " + rendererName);
            }
            Materials.Add(key, material);
            return material;
        }

        private static Material GawainUrp(string name, string category, string albedo, string normal,
            float smoothness, bool alpha = false, bool transparent = false)
        {
            string safeName = name.Replace('/', '_').Replace('\\', '_').Replace(':', '_');
            string path = MaterialRoot + "/Gawain_" + safeName + ".mat";
            AssetDatabase.DeleteAsset(path);
            var material = new Material(Shader.Find("Universal Render Pipeline/Lit")) { name = "Gawain_" + safeName };
            if (!string.IsNullOrEmpty(albedo))
            {
                string texturePath = GawainRoot + "/Materials/" + category + "/" + albedo;
                Texture2D texture = PrepareTexture(texturePath);
                if (texture == null)
                    throw new FileNotFoundException("Gawain albedo was not imported", texturePath);
                material.SetTexture("_BaseMap", texture);
            }
            if (!string.IsNullOrEmpty(normal))
            {
                string texturePath = GawainRoot + "/Materials/" + category + "/" + normal;
                Texture2D texture = PrepareTexture(texturePath, normal: true);
                if (texture == null)
                    throw new FileNotFoundException("Gawain normal map was not imported", texturePath);
                material.SetTexture("_BumpMap", texture);
                material.SetFloat("_BumpScale", 0.75f);
                material.EnableKeyword("_NORMALMAP");
            }
            material.SetColor("_BaseColor", transparent ? new Color(1f, 1f, 1f, 0.16f) : Color.white);
            material.SetFloat("_Smoothness", smoothness);
            material.SetFloat("_ScreenSpaceReflections", 0f);
            if (alpha)
            {
                material.SetFloat("_AlphaClip", 1f);
                material.SetFloat("_Cutoff", 0.28f);
                material.SetFloat("_Cull", 0f);
                material.EnableKeyword("_ALPHATEST_ON");
                material.renderQueue = (int)RenderQueue.AlphaTest;
            }
            if (transparent)
            {
                material.SetFloat("_Surface", 1f);
                material.SetFloat("_Blend", 0f);
                material.SetFloat("_ZWrite", 0f);
                material.SetFloat("_SrcBlend", 5f);
                material.SetFloat("_DstBlend", 10f);
                material.SetFloat("_SrcBlendAlpha", 1f);
                material.SetFloat("_DstBlendAlpha", 10f);
                material.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
                material.EnableKeyword("_ALPHABLEND_ON");
                material.SetShaderPassEnabled("ShadowCaster", false);
                material.renderQueue = (int)RenderQueue.Transparent;
            }
            AssetDatabase.CreateAsset(material, path);
            return material;
        }
    }
}
