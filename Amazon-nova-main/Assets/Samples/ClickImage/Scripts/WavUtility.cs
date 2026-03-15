using System;
using System.Collections.Generic;
using UnityEngine;

namespace QuestNovaBooking
{
    /// <summary>
    /// WAV file utility for audio recording and conversion
    /// </summary>
    public static class WavUtility
    {
        /// <summary>
        /// Convert AudioClip to WAV byte array
        /// </summary>
        public static byte[] FromAudioClip(AudioClip clip)
        {
            if (clip == null)
                return null;
            
            var samples = new float[clip.samples * clip.channels];
            clip.GetData(samples, 0);
            
            return EncodeToWav(samples, clip.frequency, clip.channels);
        }
        
        private static byte[] EncodeToWav(float[] samples, int frequency, int channels)
        {
            var memoryStream = new System.IO.MemoryStream(8192);
            const ushort audioFormat = 1;
            ushort numChannels = (ushort)channels;
            uint sampleRate = (uint)frequency;
            uint byteRate = sampleRate * numChannels * 2;
            ushort blockAlign = (ushort)(numChannels * 2);
            ushort bitsPerSample = 16;
            
            memoryStream.Write(System.Text.Encoding.UTF8.GetBytes("RIFF"), 0, 4);
            memoryStream.Write(BitConverter.GetBytes(36 + samples.Length * 2), 0, 4);
            memoryStream.Write(System.Text.Encoding.UTF8.GetBytes("WAVE"), 0, 4);
            memoryStream.Write(System.Text.Encoding.UTF8.GetBytes("fmt "), 0, 4);
            memoryStream.Write(BitConverter.GetBytes(16), 0, 4);
            memoryStream.Write(BitConverter.GetBytes(audioFormat), 0, 2);
            memoryStream.Write(BitConverter.GetBytes(numChannels), 0, 2);
            memoryStream.Write(BitConverter.GetBytes(sampleRate), 0, 4);
            memoryStream.Write(BitConverter.GetBytes(byteRate), 0, 4);
            memoryStream.Write(BitConverter.GetBytes(blockAlign), 0, 2);
            memoryStream.Write(BitConverter.GetBytes(bitsPerSample), 0, 2);
            memoryStream.Write(System.Text.Encoding.UTF8.GetBytes("data"), 0, 4);
            memoryStream.Write(BitConverter.GetBytes(samples.Length * 2), 0, 4);
            
            short[] intData = new short[samples.Length];
            byte[] bytesData = new byte[samples.Length * 2];
            int rescaleFactor = 32767;
            
            for (int i = 0; i < samples.Length; i++)
            {
                intData[i] = (short)(samples[i] * rescaleFactor);
                bytesData[i * 2] = (byte)(intData[i] & 0xFF);
                bytesData[i * 2 + 1] = (byte)((intData[i] >> 8) & 0xFF);
            }
            
            memoryStream.Write(bytesData, 0, bytesData.Length);
            return memoryStream.ToArray();
        }
    }
}
