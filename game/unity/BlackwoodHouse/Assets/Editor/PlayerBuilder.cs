using System;
using System.IO;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEditor.WindowsStandalone;
using UnityEngine;
using UnityEngine.Rendering;

namespace BlackwoodHouse.Editor
{
    public static class PlayerBuilder
    {
        [MenuItem("Blackwood House/Build Windows ARM64 Player")]
        public static void BuildWindowsArm64()
        {
            UserBuildSettings.architecture = OSArchitecture.ARM64;
            PlayerSettings.SetScriptingBackend(NamedBuildTarget.Standalone, ScriptingImplementation.Mono2x);
            PlayerSettings.SetGraphicsAPIs(BuildTarget.StandaloneWindows64, new[] { GraphicsDeviceType.Direct3D11 });
            string output = Argument("-blackwood-build-output") ?? "C:/Pratham/RE-1/agent-bootstrap/build/Unity-WindowsARM64/BlackwoodHouse.exe";
            string directory = Path.GetDirectoryName(output);
            if (string.IsNullOrEmpty(directory))
                throw new InvalidOperationException("A player output directory is required");
            Directory.CreateDirectory(directory);

            var options = new BuildPlayerOptions
            {
                scenes = new[] { "Assets/Scenes/VisualSlice.unity" },
                locationPathName = output,
                target = BuildTarget.StandaloneWindows64,
                options = BuildOptions.None,
            };
            BuildReport report = BuildPipeline.BuildPlayer(options);
            if (report.summary.result != BuildResult.Succeeded)
                throw new InvalidOperationException($"Windows ARM64 player build failed: {report.summary.result}");
            string evidence = Path.Combine(directory, "build-report.json");
            File.WriteAllText(evidence,
                "{\n" +
                $"  \"result\": \"{report.summary.result}\",\n" +
                $"  \"architecture\": \"{UserBuildSettings.architecture}\",\n" +
                $"  \"scriptingBackend\": \"Mono2x\",\n" +
                $"  \"output\": \"{output.Replace("\\", "/")}\",\n" +
                $"  \"bytes\": {report.summary.totalSize},\n" +
                $"  \"unityVersion\": \"{Application.unityVersion}\"\n" +
                "}\n");
            Debug.Log($"BLACKWOOD_PLAYER_BUILT {output} bytes={report.summary.totalSize}");
        }

        private static string Argument(string name)
        {
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i] == name)
                    return args[i + 1];
            }
            return null;
        }
    }
}
